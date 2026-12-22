from collections.abc import Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal

from sqlalchemy import delete, exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    NUTRIENT_COLUMNS,
    Ingredient,
    Recipe,
    RecipeIngredient,
    RecipeNote,
    Step,
    Tag,
)
from app.models.enums import RecipeCategory, RecipeRole, RecipeStatus
from app.nutrition import IngredientLine, Nutrients, RecipeNutrition, calculate
from app.repositories import ConflictError, InvalidReferenceError, UnitConversionFailed, publish
from app.schemas.recipe import (
    NutritionPreview,
    NutritionPreviewIn,
    NutritionValues,
    RecipeCreate,
    RecipeDetail,
    RecipeIngredientIn,
    RecipeIngredientRead,
    RecipeNoteIn,
    RecipeNoteRead,
    RecipeNutritionRead,
    RecipeSummary,
    RecipeUpdate,
    StepIn,
    StepRead,
)
from app.slugs import with_suffix
from app.units import UnitConversionError, to_grams

_LIST_FIELDS = ("tags", "ingredients", "steps", "notes")


# --- Queries -------------------------------------------------------------------------------


async def list_recipes(
    session: AsyncSession,
    *,
    category: RecipeCategory | None,
    role: RecipeRole | None,
    tag: str | None,
    statuses: Sequence[RecipeStatus],
    limit: int,
    offset: int,
) -> list[Recipe]:
    statement = (
        select(Recipe)
        .options(selectinload(Recipe.tags))
        .where(Recipe.status.in_(statuses))
        .order_by(Recipe.created_at.desc(), Recipe.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if category is not None:
        statement = statement.where(Recipe.category == category)
    if role is not None:
        statement = statement.where(Recipe.role == role)
    if tag is not None:
        statement = statement.where(Recipe.tags.any(func.lower(Tag.name) == tag.strip().lower()))
    return list((await session.scalars(statement)).all())


async def get_recipe(session: AsyncSession, slug: str) -> Recipe | None:
    """The recipe with everything the detail view needs loaded."""
    statement = (
        select(Recipe)
        .where(Recipe.slug == slug)
        .options(
            selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient),
            selectinload(Recipe.steps),
            selectinload(Recipe.notes),
            selectinload(Recipe.tags),
        )
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(statement)).one_or_none()


# --- Commands ------------------------------------------------------------------------------


async def create_recipe(session: AsyncSession, data: RecipeCreate) -> Recipe:
    await _ensure_slug_is_free(session, data.slug)
    lines = await resolve_ingredient_lines(session, data.ingredients)

    recipe = Recipe(**data.model_dump(exclude=set(_LIST_FIELDS)))
    recipe.tags = await resolve_tags(session, data.tags)
    recipe.ingredients = _ingredient_rows(lines)
    recipe.steps = _step_rows(data.steps)
    recipe.notes = _note_rows(data.notes)
    session.add(recipe)
    await _flush(session)
    publish.record_recipe_change(
        session,
        recipe_id=recipe.id,
        slug=recipe.slug,
        title=recipe.title,
        before=None,
        after=recipe.status,
    )

    await _commit(session)
    return await _reload(session, data.slug)


async def update_recipe(session: AsyncSession, recipe: Recipe, data: RecipeUpdate) -> Recipe:
    """Apply a partial update to a recipe loaded with :func:`get_recipe`."""
    changes = data.model_dump(exclude_unset=True, exclude=set(_LIST_FIELDS))
    if "slug" in changes and changes["slug"] != recipe.slug:
        await _ensure_slug_is_free(session, changes["slug"])
    lines = None
    if data.ingredients is not None:
        lines = await resolve_ingredient_lines(session, data.ingredients)

    status_before = recipe.status
    for field, value in changes.items():
        setattr(recipe, field, value)
    # Bump the timestamp even when only child rows change.
    recipe.updated_at = func.now()

    if data.tags is not None:
        recipe.tags = await resolve_tags(session, data.tags)

    # Child lists are replaced whole. Delete the old rows first: the unit of work inserts before
    # it deletes, which would break UNIQUE(recipe_id, position).
    if data.ingredients is not None:
        recipe.ingredients = []
    if data.steps is not None:
        recipe.steps = []
    if data.notes is not None:
        recipe.notes = []
    await session.flush()
    if lines is not None:
        recipe.ingredients = _ingredient_rows(lines)
    if data.steps is not None:
        recipe.steps = _step_rows(data.steps)
    if data.notes is not None:
        recipe.notes = _note_rows(data.notes)
    publish.record_recipe_change(
        session,
        recipe_id=recipe.id,
        slug=recipe.slug,
        title=recipe.title,
        before=status_before,
        after=recipe.status,
    )

    await _commit(session)
    return await _reload(session, recipe.slug)


async def delete_recipe(session: AsyncSession, slug: str) -> bool:
    """Delete a recipe and, through ON DELETE CASCADE, its child rows. False if not found."""
    statement = (
        delete(Recipe)
        .where(Recipe.slug == slug)
        .returning(Recipe.id, Recipe.slug, Recipe.title, Recipe.status)
    )
    deleted = (await session.execute(statement)).one_or_none()
    if deleted is not None:
        publish.record_recipe_change(
            session,
            recipe_id=deleted.id,
            slug=deleted.slug,
            title=deleted.title,
            before=deleted.status,
            after=None,
        )
    await session.commit()
    return deleted is not None


async def resolve_tags(session: AsyncSession, names: list[str]) -> list[Tag]:
    """Tags for ``names``, matched ignoring case; missing ones are created."""
    wanted: dict[str, str] = {}
    for name in names:
        cleaned = name.strip()
        if cleaned:
            wanted.setdefault(cleaned.lower(), cleaned)
    if not wanted:
        return []

    existing = await session.scalars(select(Tag).where(func.lower(Tag.name).in_(wanted)))
    by_key = {tag.name.lower(): tag for tag in existing}
    tags: list[Tag] = []
    for key, name in wanted.items():
        tag = by_key.get(key)
        if tag is None:
            tag = Tag(name=name)
            session.add(tag)
        tags.append(tag)
    return tags


async def preview_nutrition(session: AsyncSession, data: NutritionPreviewIn) -> NutritionPreview:
    """Nutrition of unsaved ingredient lines, computed as for a saved recipe. Writes nothing."""
    lines = await resolve_ingredient_lines(session, data.ingredients)
    nutrition = calculate(
        (
            IngredientLine(
                quantity_g=line.quantity_g,
                per_100g=nutrients_of(line.ingredient),
                optional=line.item.optional,
                discarded=line.item.discarded,
            )
            for line in lines
        ),
        data.servings,
    )
    return NutritionPreview(
        quantities_g=[line.quantity_g for line in lines], nutrition=_nutrition_read(nutrition)
    )


@dataclass(frozen=True, slots=True)
class ResolvedLine:
    """An ingredient line with its ingredient loaded and its amount in grams."""

    item: RecipeIngredientIn
    ingredient: Ingredient
    quantity_g: Decimal


async def resolve_ingredient_lines(
    session: AsyncSession, items: list[RecipeIngredientIn]
) -> list[ResolvedLine]:
    """Load each line's ingredient and work out its grams: ``quantity_g`` when given, otherwise
    ``display_quantity`` in ``display_unit`` converted with :func:`to_grams`.

    Raises :class:`InvalidReferenceError` for unknown ingredient ids and
    :class:`UnitConversionFailed` for the first line whose unit cannot be converted.
    """
    wanted = {item.ingredient_id for item in items}
    found: dict[int, Ingredient] = {}
    if wanted:
        rows = await session.scalars(select(Ingredient).where(Ingredient.id.in_(wanted)))
        found = {ingredient.id: ingredient for ingredient in rows}
    missing = sorted(wanted - found.keys())
    if missing:
        raise InvalidReferenceError(f"Unknown ingredient ids: {missing}")

    lines: list[ResolvedLine] = []
    for index, item in enumerate(items):
        ingredient = found[item.ingredient_id]
        quantity_g = item.quantity_g
        if quantity_g is None:
            # The schema guarantees both display fields when quantity_g is missing.
            assert item.display_quantity is not None and item.display_unit is not None
            try:
                quantity_g = to_grams(
                    item.display_quantity,
                    item.display_unit,
                    conversions={c.unit: c.grams for c in ingredient.unit_conversions},
                    density_g_per_ml=ingredient.density_g_per_ml,
                )
            except UnitConversionError as error:
                raise UnitConversionFailed(
                    index=index,
                    ingredient_id=ingredient.id,
                    ingredient_name=ingredient.name,
                    unit=item.display_unit,
                    reason=str(error),
                ) from error
        lines.append(ResolvedLine(item, ingredient, quantity_g))
    return lines


# --- Responses -----------------------------------------------------------------------------


def nutrients_of(ingredient: Ingredient) -> Nutrients:
    return Nutrients(**{column: getattr(ingredient, column) for column in NUTRIENT_COLUMNS})


def to_summary(recipe: Recipe) -> RecipeSummary:
    return RecipeSummary(**_summary_fields(recipe))


def to_detail(recipe: Recipe) -> RecipeDetail:
    nutrition = calculate(
        (
            IngredientLine(
                quantity_g=line.quantity_g,
                per_100g=nutrients_of(line.ingredient),
                optional=line.optional,
                discarded=line.discarded,
            )
            for line in recipe.ingredients
        ),
        recipe.servings,
    )
    return RecipeDetail(
        **_summary_fields(recipe),
        source_url=recipe.source_url,
        ingredients=[
            RecipeIngredientRead(
                position=line.position,
                ingredient_id=line.ingredient_id,
                ingredient_name=line.ingredient.name,
                quantity_g=line.quantity_g,
                display_quantity=line.display_quantity,
                display_unit=line.display_unit,
                note=line.note,
                group_name=line.group_name,
                optional=line.optional,
                discarded=line.discarded,
            )
            for line in recipe.ingredients
        ],
        steps=[
            StepRead(
                position=step.position,
                instruction=step.instruction,
                stage_label=step.stage_label,
                condition_label=step.condition_label,
            )
            for step in recipe.steps
        ],
        notes=[
            RecipeNoteRead(
                position=note.position,
                type=note.type,
                related_to=note.related_to,
                content=note.content,
                created_at=note.created_at,
            )
            for note in recipe.notes
        ],
        nutrition=_nutrition_read(nutrition),
    )


def _nutrition_read(nutrition: RecipeNutrition) -> RecipeNutritionRead:
    return RecipeNutritionRead(
        total=NutritionValues(**asdict(nutrition.total)),
        per_serving=NutritionValues(**asdict(nutrition.per_serving)),
    )


def _summary_fields(recipe: Recipe) -> dict[str, object]:
    return {
        "id": recipe.id,
        "slug": recipe.slug,
        "title": recipe.title,
        "description": recipe.description,
        "category": recipe.category,
        "role": recipe.role,
        "servings": recipe.servings,
        "prep_min": recipe.prep_min,
        "cook_min": recipe.cook_min,
        "fridge_days": recipe.fridge_days,
        "freezer_days": recipe.freezer_days,
        "image_url": recipe.image_url,
        "status": recipe.status,
        "tags": [tag.name for tag in recipe.tags],
        "created_at": recipe.created_at,
        "updated_at": recipe.updated_at,
    }


# --- Helpers -------------------------------------------------------------------------------


def _ingredient_rows(lines: list[ResolvedLine]) -> list[RecipeIngredient]:
    return [
        RecipeIngredient(
            position=i, **line.item.model_dump(exclude={"quantity_g"}), quantity_g=line.quantity_g
        )
        for i, line in enumerate(lines)
    ]


def _step_rows(items: list[StepIn]) -> list[Step]:
    return [Step(position=i, **item.model_dump()) for i, item in enumerate(items)]


def _note_rows(items: list[RecipeNoteIn]) -> list[RecipeNote]:
    return [RecipeNote(position=i, **item.model_dump()) for i, item in enumerate(items)]


async def _ensure_slug_is_free(session: AsyncSession, slug: str) -> None:
    if await session.scalar(select(exists().where(Recipe.slug == slug))):
        raise ConflictError(f"A recipe with slug {slug!r} already exists")


async def _flush(session: AsyncSession) -> None:
    try:
        await session.flush()
    except IntegrityError as error:
        # A concurrent request took the slug (or a tag name) between the check and the flush.
        await session.rollback()
        raise ConflictError("The recipe conflicts with an existing one") from error


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as error:
        # A concurrent request took the slug (or a tag name) between the check and the commit.
        await session.rollback()
        raise ConflictError("The recipe conflicts with an existing one") from error


async def _reload(session: AsyncSession, slug: str) -> Recipe:
    recipe = await get_recipe(session, slug)
    assert recipe is not None
    return recipe


async def free_slug(session: AsyncSession, wanted: str) -> str:
    """``wanted`` if no recipe has it, else ``wanted-2``, ``wanted-3``... the first one free."""
    taken = set(
        (
            await session.scalars(
                select(Recipe.slug).where(
                    Recipe.slug.like(f"{_escape_like(wanted[:150])}%", escape="\\")
                )
            )
        ).all()
    )
    if wanted not in taken:
        return wanted
    number = 2
    while with_suffix(wanted, number) in taken:
        number += 1
    return with_suffix(wanted, number)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
