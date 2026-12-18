"""Load the seed data (the six mock recipes and their ingredients). Run with
``uv run python -m app.seed``.

For local development and tests only. It overwrites the seed recipes and ingredients, so it must
never run against production: it refuses to when APP_ENV is "production".

Idempotent: ingredients are matched by name and recipes by slug and updated in place, so running
it again leaves the same data (recipe and ingredient ids and ``created_at`` included; a recipe's
ingredient lines, steps and notes are rewritten). Recipes and ingredients that are not in the
seed are left alone; seed ingredients edited through the API are reset to the seed values.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    NUTRIENT_COLUMNS,
    Ingredient,
    Recipe,
    RecipeIngredient,
    RecipeNote,
    Step,
    UnitConversion,
)
from app.models.enums import RecipeStatus
from app.repositories.recipes import get_recipe, resolve_tags
from app.seed.data import INGREDIENTS, RECIPES, IngredientSeed, RecipeSeed
from app.units import to_grams


class SeedRefusedError(RuntimeError):
    """The seed was asked to run in production."""


@dataclass
class SeedResult:
    ingredients_created: int = 0
    ingredients_updated: int = 0
    recipes_created: int = 0
    recipes_updated: int = 0


async def seed(session: AsyncSession, *, app_env: str) -> SeedResult:
    """Insert or update every seed ingredient and recipe, and commit.

    Raises :class:`SeedRefusedError`, before touching the database, when ``app_env`` is
    ``"production"``.
    """
    if app_env.strip().lower() == "production":
        raise SeedRefusedError(
            "Refusing to seed: APP_ENV is 'production'. The seed overwrites data and is only "
            "for local development and tests."
        )
    result = SeedResult()
    ingredients: dict[str, Ingredient] = {}
    for item in INGREDIENTS:
        ingredient, created = await _upsert_ingredient(session, item)
        ingredients[item.name] = ingredient
        if created:
            result.ingredients_created += 1
        else:
            result.ingredients_updated += 1
    await session.flush()

    for recipe_seed in RECIPES:
        created = await _upsert_recipe(session, recipe_seed, ingredients)
        if created:
            result.recipes_created += 1
        else:
            result.recipes_updated += 1

    await session.commit()
    return result


async def _upsert_ingredient(
    session: AsyncSession, item: IngredientSeed
) -> tuple[Ingredient, bool]:
    ingredient = await session.scalar(select(Ingredient).where(Ingredient.name == item.name))
    created = ingredient is None
    if ingredient is None:
        ingredient = Ingredient(name=item.name, unit_conversions=[])
        session.add(ingredient)

    ingredient.aliases = list(item.aliases)
    ingredient.category = item.category
    for column in NUTRIENT_COLUMNS:
        setattr(ingredient, column, getattr(item.per_100g, column))
    ingredient.density_g_per_ml = item.density_g_per_ml
    ingredient.source = item.source.value
    ingredient.source_id = item.source_id

    # Update conversions in place instead of replacing the list, so a re-run changes nothing.
    existing = {conversion.unit: conversion for conversion in ingredient.unit_conversions}
    for unit, grams in item.conversions.items():
        if unit in existing:
            existing[unit].grams = grams
        else:
            ingredient.unit_conversions.append(UnitConversion(unit=unit, grams=grams))
    ingredient.unit_conversions = [
        conversion
        for conversion in ingredient.unit_conversions
        if conversion.unit in item.conversions
    ]
    return ingredient, created


async def _upsert_recipe(
    session: AsyncSession, item: RecipeSeed, ingredients: dict[str, Ingredient]
) -> bool:
    recipe = await get_recipe(session, item.slug)
    created = recipe is None
    if recipe is None:
        recipe = Recipe(slug=item.slug, ingredients=[], steps=[], notes=[], tags=[])
        session.add(recipe)
    else:
        # Clear child rows first: the unit of work inserts before it deletes, which would
        # break UNIQUE(recipe_id, position).
        recipe.ingredients = []
        recipe.steps = []
        recipe.notes = []
        await session.flush()

    recipe.title = item.title
    recipe.description = item.description
    recipe.category = item.category.value
    recipe.role = item.role.value
    recipe.servings = item.servings
    recipe.prep_min = item.prep_min
    recipe.cook_min = item.cook_min
    recipe.image_url = item.image_url
    recipe.status = RecipeStatus.PUBLISHED.value
    recipe.tags = await resolve_tags(session, list(item.tags))

    position = 0
    rows: list[RecipeIngredient] = []
    for group in item.groups:
        for line in group.lines:
            ingredient = ingredients[line.ingredient]
            rows.append(
                RecipeIngredient(
                    ingredient_id=ingredient.id,
                    quantity_g=to_grams(
                        line.quantity,
                        line.unit,
                        conversions={c.unit: c.grams for c in ingredient.unit_conversions},
                        density_g_per_ml=ingredient.density_g_per_ml,
                    ),
                    display_quantity=line.quantity,
                    display_unit=line.unit,
                    note=line.note,
                    group_name=group.name,
                    position=position,
                    optional=line.optional,
                    discarded=line.discarded,
                )
            )
            position += 1
    recipe.ingredients = rows
    recipe.steps = [
        Step(
            position=i,
            instruction=step.instruction,
            stage_label=step.stage_label,
            condition_label=step.condition_label,
        )
        for i, step in enumerate(item.steps)
    ]
    recipe.notes = [
        RecipeNote(
            position=i,
            type=note.type.value,
            related_to=note.related_to,
            content=note.content,
            created_at=note.created_at,
        )
        for i, note in enumerate(item.notes)
    ]
    return created
