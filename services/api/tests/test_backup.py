"""The JSON backup: export, import (upsert by slug and name) and the production guard."""

import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.backup import Backup, BackupError, export_backup, import_backup
from app.backup.__main__ import main
from app.config import Settings
from app.models import Ingredient, Recipe
from app.seed import seed
from app.seed.data import INGREDIENTS, RECIPES

_DROP = {"id", "ingredient_id", "created_at", "updated_at"}


def _content(value: Any) -> Any:
    """The part of an exported item that must survive a restore (no ids or timestamps)."""
    if isinstance(value, dict):
        return {k: _content(v) for k, v in value.items() if k not in _DROP}
    if isinstance(value, list):
        return [_content(item) for item in value]
    return value


def _by_key(backup: Backup) -> dict[str, Any]:
    dump = json.loads(backup.model_dump_json())
    return {
        "ingredients": {i["name"]: _content(i) for i in dump["ingredients"]},
        "recipes": {r["slug"]: _content(r) for r in dump["recipes"]},
    }


async def _count(session: AsyncSession, model: Any) -> int:
    return await session.scalar(select(func.count()).select_from(model)) or 0


@pytest.fixture
async def seeded(session: AsyncSession) -> Backup:
    await seed(session, app_env="test")
    return await export_backup(session)


async def test_export_has_everything_with_conversions(seeded: Backup) -> None:
    assert len(seeded.ingredients) == len(INGREDIENTS)
    assert len(seeded.recipes) == len(RECIPES)
    assert any(i.unit_conversions for i in seeded.ingredients)
    recipe = seeded.recipes[0]
    assert recipe.ingredients[0].ingredient_name
    assert recipe.nutrition.total.kcal > 0
    # Valid JSON that comes back as the same backup.
    assert Backup.model_validate_json(seeded.model_dump_json()) == seeded


async def test_restore_after_deleting_data(session: AsyncSession, seeded: Backup) -> None:
    before = _by_key(seeded)
    # Delete a recipe, then an ingredient nobody else uses, and edit another recipe.
    gone = seeded.recipes[0]
    await session.execute(delete(Recipe).where(Recipe.slug == gone.slug))
    used = {line.ingredient_name for r in seeded.recipes[1:] for line in r.ingredients}
    orphan = next(i.name for i in seeded.ingredients if i.name not in used)
    await session.execute(delete(Ingredient).where(Ingredient.name == orphan))
    await session.execute(
        update(Recipe).where(Recipe.slug == seeded.recipes[1].slug).values(title="X")
    )
    await session.commit()

    restored = Backup.model_validate_json(seeded.model_dump_json())
    result = await import_backup(session, restored, app_env="test")

    assert result.recipes_created == 1
    assert result.ingredients_created == 1
    assert result.recipes_updated == len(RECIPES) - 1
    assert _by_key(await export_backup(session)) == before


async def test_import_twice_changes_nothing(session: AsyncSession, seeded: Backup) -> None:
    before = _by_key(seeded)
    counts = (await _count(session, Recipe), await _count(session, Ingredient))

    for _ in range(2):
        result = await import_backup(session, seeded, app_env="test")
        assert result.recipes_created == 0
        assert result.ingredients_created == 0
        assert (await _count(session, Recipe), await _count(session, Ingredient)) == counts
        assert _by_key(await export_backup(session)) == before


async def test_drafts_and_new_recipes_survive(session: AsyncSession, seeded: Backup) -> None:
    session.add(
        Recipe(slug="borrador", title="Borrador", category="comida", servings=2, status="draft")
    )
    await session.commit()
    backup = await export_backup(session)
    assert next(r for r in backup.recipes if r.slug == "borrador").status == "draft"

    await session.execute(delete(Recipe).where(Recipe.slug == "borrador"))
    await session.commit()
    await import_backup(session, backup, app_env="test")
    restored = next(r for r in (await export_backup(session)).recipes if r.slug == "borrador")
    assert restored.status == "draft"


async def test_import_refuses_production(session: AsyncSession, seeded: Backup) -> None:
    with pytest.raises(BackupError, match="production"):
        await import_backup(session, seeded, app_env="production")
    with pytest.raises(BackupError, match="production"):
        await import_backup(session, seeded, app_env=" Production ")
    await import_backup(session, seeded, app_env="production", allow_production=True)


async def test_import_rejects_a_recipe_with_an_unknown_ingredient(
    session: AsyncSession, seeded: Backup
) -> None:
    broken = seeded.model_copy(deep=True)
    broken.ingredients = broken.ingredients[:-1]
    # The last ingredient is used by some recipe in the seed, or the test is meaningless.
    assert any(
        line.ingredient_name == seeded.ingredients[-1].name
        for recipe in broken.recipes
        for line in recipe.ingredients
    )
    with pytest.raises(BackupError, match="not in the backup"):
        await import_backup(session, broken, app_env="test")


async def test_cli_refuses_production_without_reading_the_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("app.backup.__main__.get_settings", lambda: Settings(app_env="production"))
    code = await main(["import", str(tmp_path / "missing.json")])
    assert code == 1
    assert "production" in capsys.readouterr().err


async def test_cli_export_writes_a_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, session: AsyncSession, seeded: Backup
) -> None:
    # Reuse the test transaction so the export sees the seeded rows.
    from contextlib import asynccontextmanager

    class _Maker:
        def __call__(self) -> Any:
            @asynccontextmanager
            async def scope() -> Any:
                yield session

            return scope()

    monkeypatch.setattr("app.backup.__main__.create_sessionmaker", lambda engine: _Maker())
    target = tmp_path / "backup.json"
    assert await main(["export", str(target)]) == 0
    saved = Backup.model_validate_json(target.read_text(encoding="utf-8"))
    assert _by_key(saved) == _by_key(seeded)
    # Importing the file with the CLI works too.
    assert await main(["import", str(target)]) == 0
