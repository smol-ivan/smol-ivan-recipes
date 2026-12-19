"""JSON backup of the recipes and ingredients: ``python -m app.backup export|import FILE``.

The file holds the API's own read schemas (``IngredientRead``, ``RecipeDetail``), so it is what
``GET /ingredients`` and ``GET /recipes/{slug}`` return. Ids and timestamps are written but
ignored on import (they belong to one database): ingredients are matched by name and recipes by
slug, and recipe lines point at ingredients by ``ingredient_name``. Importing is therefore an
upsert and can be repeated. Nutrition in the file is derived and ignored too.

Every item is committed on its own, so a failure half way leaves the items done so far; run the
import again once the problem is fixed.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import RecipeStatus
from app.repositories import ingredients as ingredients_repo
from app.repositories import recipes as recipes_repo
from app.schemas.ingredient import IngredientCreate, IngredientRead, IngredientUpdate
from app.schemas.recipe import (
    RecipeCreate,
    RecipeDetail,
    RecipeIngredientIn,
    RecipeIngredientRead,
    RecipeNoteIn,
    RecipeUpdate,
    StepIn,
)


class BackupError(RuntimeError):
    """The backup cannot be imported (production guard, or a recipe uses an unknown ingredient)."""


class Backup(BaseModel):
    version: Literal[1] = 1
    exported_at: datetime
    ingredients: list[IngredientRead]
    recipes: list[RecipeDetail]


@dataclass
class ImportResult:
    ingredients_created: int = 0
    ingredients_updated: int = 0
    recipes_created: int = 0
    recipes_updated: int = 0


async def export_backup(session: AsyncSession) -> Backup:
    """Every ingredient and every recipe, drafts included, oldest first."""
    ingredients = await ingredients_repo.all_ingredients(session)
    summaries = await recipes_repo.list_recipes(
        session,
        category=None,
        role=None,
        tag=None,
        statuses=list(RecipeStatus),
        limit=1_000_000,
        offset=0,
    )
    details: list[RecipeDetail] = []
    for summary in sorted(summaries, key=lambda recipe: recipe.id):
        recipe = await recipes_repo.get_recipe(session, summary.slug)
        assert recipe is not None
        details.append(recipes_repo.to_detail(recipe))
    return Backup(
        exported_at=datetime.now(UTC),
        ingredients=[IngredientRead.model_validate(i) for i in ingredients],
        recipes=details,
    )


async def import_backup(
    session: AsyncSession, backup: Backup, *, app_env: str, allow_production: bool = False
) -> ImportResult:
    """Upsert the ingredients (by name), then the recipes (by slug). Refuses to run when
    ``app_env`` is "production" unless ``allow_production`` is set."""
    if app_env.strip().lower() == "production" and not allow_production:
        raise BackupError(
            "Refusing to import: APP_ENV is 'production'. An import overwrites recipes and "
            "ingredients; pass --allow-production if that is what you want."
        )
    result = ImportResult()

    ids: dict[str, int] = {}
    for item in backup.ingredients:
        fields = item.model_dump(exclude={"id", "unit_conversions"})
        conversions = [c.model_dump() for c in item.unit_conversions]
        existing = await ingredients_repo.get_ingredient_by_name(session, item.name)
        if existing is None:
            created = await ingredients_repo.create_ingredient(
                session, IngredientCreate(**fields, unit_conversions=conversions)
            )
            ids[item.name] = created.id
            result.ingredients_created += 1
        else:
            await ingredients_repo.update_ingredient(
                session, existing, IngredientUpdate(**fields, unit_conversions=conversions)
            )
            ids[item.name] = existing.id
            result.ingredients_updated += 1

    for recipe in backup.recipes:
        lines = [_line(recipe.slug, line, ids) for line in recipe.ingredients]
        common = {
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
            "source_url": recipe.source_url,
            "status": recipe.status,
            "tags": recipe.tags,
            "ingredients": lines,
            "steps": [StepIn(**s.model_dump(exclude={"position"})) for s in recipe.steps],
            "notes": [
                RecipeNoteIn(**n.model_dump(exclude={"position", "created_at"}))
                for n in recipe.notes
            ],
        }
        existing_recipe = await recipes_repo.get_recipe(session, recipe.slug)
        if existing_recipe is None:
            await recipes_repo.create_recipe(session, RecipeCreate(slug=recipe.slug, **common))
            result.recipes_created += 1
        else:
            await recipes_repo.update_recipe(session, existing_recipe, RecipeUpdate(**common))
            result.recipes_updated += 1
    return result


def _line(slug: str, line: RecipeIngredientRead, ids: dict[str, int]) -> RecipeIngredientIn:
    ingredient_id = ids.get(line.ingredient_name)
    if ingredient_id is None:
        raise BackupError(
            f"Recipe {slug!r} uses the ingredient {line.ingredient_name!r}, "
            "which is not in the backup"
        )
    return RecipeIngredientIn(
        ingredient_id=ingredient_id,
        quantity_g=line.quantity_g,
        display_quantity=line.display_quantity,
        display_unit=line.display_unit,
        note=line.note,
        group_name=line.group_name,
        optional=line.optional,
        discarded=line.discarded,
    )
