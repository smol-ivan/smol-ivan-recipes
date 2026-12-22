from sqlalchemy import exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Ingredient, Recipe, RecipeIngredient, UnitConversion
from app.repositories import ConflictError, publish
from app.schemas.ingredient import (
    IngredientCreate,
    IngredientUpdate,
    RecipeRef,
    UnitConversionIn,
)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def search_ingredients(
    session: AsyncSession,
    q: str | None,
    *,
    limit: int,
    offset: int,
    sources: list[str] | None = None,
) -> list[Ingredient]:
    """Ingredients whose name or any alias contains ``q``, ignoring case and accents.

    ``sources`` keeps only the ingredients whose nutrients come from one of them.
    """
    statement = select(Ingredient).order_by(Ingredient.name).limit(limit).offset(offset)
    if sources:
        statement = statement.where(Ingredient.source.in_(sources))
    if q and q.strip():
        pattern = func.unaccent(f"%{_escape_like(q.strip())}%")
        aliases = func.unnest(Ingredient.aliases).table_valued("alias").render_derived()
        alias_matches = exists(
            select(1)
            .select_from(aliases)
            .where(func.unaccent(aliases.c.alias).ilike(pattern, escape="\\"))
        )
        statement = statement.where(
            or_(func.unaccent(Ingredient.name).ilike(pattern, escape="\\"), alias_matches)
        )
    return list((await session.scalars(statement)).all())


async def get_ingredient(session: AsyncSession, ingredient_id: int) -> Ingredient | None:
    statement = (
        select(Ingredient)
        .where(Ingredient.id == ingredient_id)
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(statement)).one_or_none()


async def get_ingredient_by_name(session: AsyncSession, name: str) -> Ingredient | None:
    statement = (
        select(Ingredient).where(Ingredient.name == name).execution_options(populate_existing=True)
    )
    return (await session.scalars(statement)).one_or_none()


async def create_ingredient(session: AsyncSession, data: IngredientCreate) -> Ingredient:
    await _ensure_name_is_free(session, data.name)
    ingredient = Ingredient(
        **data.model_dump(exclude={"unit_conversions"}),
        unit_conversions=_conversions(data.unit_conversions),
    )
    session.add(ingredient)
    await _commit(session)
    loaded = await get_ingredient(session, ingredient.id)
    assert loaded is not None
    return loaded


async def update_ingredient(
    session: AsyncSession, ingredient: Ingredient, data: IngredientUpdate
) -> Ingredient:
    changes = data.model_dump(exclude_unset=True, exclude={"unit_conversions"})
    if "name" in changes and changes["name"] != ingredient.name:
        await _ensure_name_is_free(session, changes["name"])
    for field, value in changes.items():
        setattr(ingredient, field, value)

    if data.unit_conversions is not None:
        # Delete the old rows before inserting the new ones, or UNIQUE(ingredient_id, unit)
        # fails when a unit is kept: the unit of work inserts before it deletes.
        ingredient.unit_conversions = []
        await session.flush()
        ingredient.unit_conversions = _conversions(data.unit_conversions)

    await publish.record_ingredient_change(
        session, ingredient_id=ingredient.id, ingredient_name=ingredient.name
    )
    await _commit(session)
    loaded = await get_ingredient(session, ingredient.id)
    assert loaded is not None
    return loaded


def _conversions(items: list[UnitConversionIn]) -> list[UnitConversion]:
    return [UnitConversion(unit=item.unit.strip(), grams=item.grams) for item in items]


async def _ensure_name_is_free(session: AsyncSession, name: str) -> None:
    taken = await session.scalar(select(exists().where(Ingredient.name == name)))
    if taken:
        raise ConflictError(f"An ingredient named {name!r} already exists")


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as error:
        # A concurrent request took the name between the check and the commit.
        await session.rollback()
        raise ConflictError("The ingredient conflicts with an existing one") from error


async def all_ingredients(session: AsyncSession) -> list[Ingredient]:
    """The whole catalog, with unit conversions (it is small: used to match ingested recipes)."""
    return list((await session.scalars(select(Ingredient).order_by(Ingredient.name))).all())


async def recipes_using(session: AsyncSession, ingredient_id: int) -> list[RecipeRef]:
    """The recipes that list the ingredient, by title."""
    statement = (
        select(Recipe.slug, Recipe.title)
        .where(
            exists().where(
                RecipeIngredient.recipe_id == Recipe.id,
                RecipeIngredient.ingredient_id == ingredient_id,
            )
        )
        .order_by(Recipe.title)
    )
    return [RecipeRef(slug=slug, title=title) for slug, title in await session.execute(statement)]


async def delete_ingredient(session: AsyncSession, ingredient: Ingredient) -> list[RecipeRef]:
    """Delete the ingredient (and its unit conversions) unless a recipe uses it.

    Returns the recipes that use it, and deletes nothing, when there are any.
    """
    using = await recipes_using(session, ingredient.id)
    if using:
        return using
    await session.delete(ingredient)
    try:
        await session.commit()
    except IntegrityError:
        # A recipe started using it between the check and the commit (the FK is RESTRICT).
        await session.rollback()
        return await recipes_using(session, ingredient.id)
    return []
