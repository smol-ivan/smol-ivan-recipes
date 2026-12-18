from dataclasses import asdict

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
from app.nutrition import IngredientLine, Nutrients, calculate
from app.repositories import ConflictError, InvalidReferenceError
from app.schemas.recipe import (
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

_LIST_FIELDS = ("tags", "ingredients", "steps", "notes")


# --- Queries -------------------------------------------------------------------------------


async def list_recipes(
    session: AsyncSession,
    *,
    category: RecipeCategory | None,
    role: RecipeRole | None,
    tag: str | None,
    status: RecipeStatus,
    limit: int,
    offset: int,
) -> list[Recipe]:
    statement = (
        select(Recipe)
        .options(selectinload(Recipe.tags))
        .where(Recipe.status == status)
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
    await _ensure_ingredients_exist(session, data.ingredients)

    recipe = Recipe(**data.model_dump(exclude=set(_LIST_FIELDS)))
    recipe.tags = await resolve_tags(session, data.tags)
    recipe.ingredients = _ingredient_rows(data.ingredients)
    recipe.steps = _step_rows(data.steps)
    recipe.notes = _note_rows(data.notes)
    session.add(recipe)

    await _commit(session)
    return await _reload(session, data.slug)


async def update_recipe(session: AsyncSession, recipe: Recipe, data: RecipeUpdate) -> Recipe:
    """Apply a partial update to a recipe loaded with :func:`get_recipe`."""
    changes = data.model_dump(exclude_unset=True, exclude=set(_LIST_FIELDS))
    if "slug" in changes and changes["slug"] != recipe.slug:
        await _ensure_slug_is_free(session, changes["slug"])
    if data.ingredients is not None:
        await _ensure_ingredients_exist(session, data.ingredients)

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
    if data.ingredients is not None:
        recipe.ingredients = _ingredient_rows(data.ingredients)
    if data.steps is not None:
        recipe.steps = _step_rows(data.steps)
    if data.notes is not None:
        recipe.notes = _note_rows(data.notes)

    await _commit(session)
    return await _reload(session, recipe.slug)


async def delete_recipe(session: AsyncSession, slug: str) -> bool:
    """Delete a recipe and, through ON DELETE CASCADE, its child rows. False if not found."""
    deleted = await session.scalar(delete(Recipe).where(Recipe.slug == slug).returning(Recipe.id))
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
        nutrition=RecipeNutritionRead(
            total=NutritionValues(**asdict(nutrition.total)),
            per_serving=NutritionValues(**asdict(nutrition.per_serving)),
        ),
    )


def _summary_fields(recipe: Recipe) -> dict[str, object]:
    return {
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


def _ingredient_rows(items: list[RecipeIngredientIn]) -> list[RecipeIngredient]:
    return [RecipeIngredient(position=i, **item.model_dump()) for i, item in enumerate(items)]


def _step_rows(items: list[StepIn]) -> list[Step]:
    return [Step(position=i, **item.model_dump()) for i, item in enumerate(items)]


def _note_rows(items: list[RecipeNoteIn]) -> list[RecipeNote]:
    return [RecipeNote(position=i, **item.model_dump()) for i, item in enumerate(items)]


async def _ensure_slug_is_free(session: AsyncSession, slug: str) -> None:
    if await session.scalar(select(exists().where(Recipe.slug == slug))):
        raise ConflictError(f"A recipe with slug {slug!r} already exists")


async def _ensure_ingredients_exist(session: AsyncSession, items: list[RecipeIngredientIn]) -> None:
    wanted = {item.ingredient_id for item in items}
    if not wanted:
        return
    found = set(await session.scalars(select(Ingredient.id).where(Ingredient.id.in_(wanted))))
    missing = sorted(wanted - found)
    if missing:
        raise InvalidReferenceError(f"Unknown ingredient ids: {missing}")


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
