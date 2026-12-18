"""Integration tests for the seed against a real Postgres."""

from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Ingredient,
    Recipe,
    RecipeIngredient,
    RecipeNote,
    Step,
    Tag,
    UnitConversion,
    recipe_tags,
)
from app.seed import seed
from app.seed.data import INGREDIENTS, RECIPES

TABLES: tuple[Any, ...] = (
    Ingredient,
    UnitConversion,
    Recipe,
    RecipeIngredient,
    Step,
    RecipeNote,
    Tag,
    recipe_tags,
)


async def _counts(session: AsyncSession) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table in TABLES:
        selectable = table if hasattr(table, "c") else table.__table__
        count = await session.scalar(select(func.count()).select_from(selectable))
        counts[selectable.name] = count or 0
    return counts


async def _snapshot(session: AsyncSession) -> list[tuple[Any, ...]]:
    rows = await session.execute(
        select(Recipe.id, Recipe.slug, Recipe.created_at, Recipe.updated_at).order_by(Recipe.id)
    )
    return [tuple(row) for row in rows]


async def test_seed_loads_the_six_recipes_published(session: AsyncSession) -> None:
    result = await seed(session)

    assert result.recipes_created == 6
    assert result.ingredients_created == len(INGREDIENTS)
    recipes = (await session.scalars(select(Recipe))).all()
    assert sorted(recipe.slug for recipe in recipes) == sorted(r.slug for r in RECIPES)
    assert {recipe.status for recipe in recipes} == {"published"}


async def test_seed_is_idempotent(session: AsyncSession) -> None:
    await seed(session)
    counts = await _counts(session)
    snapshot = await _snapshot(session)

    result = await seed(session)

    assert result.recipes_created == 0
    assert result.recipes_updated == 6
    assert result.ingredients_created == 0
    assert await _counts(session) == counts
    assert await _snapshot(session) == snapshot


async def test_seed_quantities_are_in_grams(session: AsyncSession) -> None:
    await seed(session)

    async def grams(slug: str, ingredient: str) -> list[float]:
        rows = await session.scalars(
            select(RecipeIngredient.quantity_g)
            .join(Recipe)
            .join(Ingredient)
            .where(Recipe.slug == slug, Ingredient.name == ingredient)
            .order_by(RecipeIngredient.position)
        )
        return [float(value) for value in rows]

    salmon = "salmon-glaseado-soya-jengibre"
    assert await grams(salmon, "salmón") == [400.0]  # 2 filete x 200 g
    assert await grams(salmon, "ajo") == [3.0]  # 1 diente
    assert await grams(salmon, "salsa de soya") == [48.69]  # 45 ml x 1.082 g/ml
    assert await grams(salmon, "aceite de canola") == [14.21]  # 15 ml x 0.947 g/ml
    assert await grams(salmon, "cebollín") == [30.0]  # 2 tallo x 15 g
    assert await grams("pollo-asado-limon-romero", "ajo") == [40.0]  # 1 cabeza
    assert await grams("pollo-asado-limon-romero", "limón amarillo") == [116.0]  # 2 pieza
    assert await grams("te-frio-hibisco-cardamomo", "hielo") == [150.0]  # 6 cubo x 25 g
    assert await grams("caldo-claro-shiitake-cebollin", "hongo shiitake deshidratado") == [28.8]


async def test_seed_keeps_mock_display_data(session: AsyncSession) -> None:
    await seed(session)

    steps = (
        await session.scalars(
            select(Step).join(Recipe).where(Recipe.slug == "salmon-glaseado-soya-jengibre")
        )
    ).all()
    notes = (
        await session.scalars(
            select(RecipeNote)
            .join(Recipe)
            .where(Recipe.slug == "salmon-glaseado-soya-jengibre")
            .order_by(RecipeNote.position)
        )
    ).all()

    assert len(steps) == 5
    assert all(step.condition_label for step in steps)
    assert [(note.type, note.related_to) for note in notes] == [
        ("technique", "Piel de pescado"),
        ("substitution", "Mirin"),
    ]


async def test_seeded_recipe_detail_has_nutrition(
    session: AsyncSession, client: httpx.AsyncClient
) -> None:
    await seed(session)

    response = await client.get("/recipes/pasta-cacio-e-pepe-artesanal")

    assert response.status_code == 200
    nutrition = response.json()["nutrition"]
    # pasta 200 g (371 kcal/100 g) + pecorino 120 g (387) + pepper 6 g (251) + water 2000 g (0)
    # = 742 + 464.4 + 15.06 = 1221.46 -> 1221; per serving 610.73 -> 611
    assert nutrition["total"]["kcal"] == 1221
    assert nutrition["per_serving"]["kcal"] == 611
    # sodium: 12 + 1719.6 + 1.2 + 40 (water) = 1772.8 -> 1773
    assert nutrition["total"]["sodium_mg"] == 1773
