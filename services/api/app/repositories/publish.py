"""Pending changes of the public site and the deploys that publish them (D96, D97).

The recording functions add rows to the caller's session and never commit: the change and its
pending row are saved in the same transaction.
"""

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import delete, func, insert, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PendingChange, PublishRun, Recipe, RecipeIngredient
from app.models.enums import PendingChangeKind, PublishStatus, RecipeStatus

ACTIVE_STATUSES = (PublishStatus.QUEUED, PublishStatus.IN_PROGRESS)


def recipe_change_kind(
    before: RecipeStatus | str | None, after: RecipeStatus | str | None
) -> PendingChangeKind | None:
    """What a change to a recipe means for the public site; None if the site does not change.

    ``before`` is None for a new recipe and ``after`` is None for a deleted one.
    """
    was = before is not None and RecipeStatus(before) == RecipeStatus.PUBLISHED
    is_ = after is not None and RecipeStatus(after) == RecipeStatus.PUBLISHED
    if before is None:
        return PendingChangeKind.RECIPE_CREATED if is_ else None
    if after is None:
        return PendingChangeKind.RECIPE_DELETED if was else None
    if was and is_:
        return PendingChangeKind.RECIPE_UPDATED
    if is_:
        return PendingChangeKind.RECIPE_PUBLISHED
    if was:
        return PendingChangeKind.RECIPE_UNPUBLISHED
    return None


def record_recipe_change(
    session: AsyncSession,
    *,
    recipe_id: int,
    slug: str,
    title: str,
    before: RecipeStatus | str | None,
    after: RecipeStatus | str | None,
) -> PendingChangeKind | None:
    kind = recipe_change_kind(before, after)
    if kind is not None:
        session.add(
            PendingChange(kind=kind, recipe_id=recipe_id, recipe_slug=slug, recipe_title=title)
        )
    return kind


async def record_ingredient_change(
    session: AsyncSession, *, ingredient_id: int, ingredient_name: str
) -> None:
    """One pending row for each published recipe that uses the ingredient: its nutrition (and
    maybe the ingredient's name) changes on the public page."""
    published_using = (
        select(
            literal(PendingChangeKind.INGREDIENT_UPDATED.value),
            Recipe.id,
            Recipe.slug,
            Recipe.title,
            literal(ingredient_id),
            literal(ingredient_name),
        )
        .where(
            Recipe.status == RecipeStatus.PUBLISHED,
            Recipe.id.in_(
                select(RecipeIngredient.recipe_id).where(
                    RecipeIngredient.ingredient_id == ingredient_id
                )
            ),
        )
        .order_by(Recipe.id)
    )
    await session.execute(
        insert(PendingChange).from_select(
            [
                "kind",
                "recipe_id",
                "recipe_slug",
                "recipe_title",
                "ingredient_id",
                "ingredient_name",
            ],
            published_using,
        )
    )


@dataclass
class PendingRecipe:
    """Every pending change of one recipe, grouped."""

    recipe_id: int
    slug: str
    title: str
    last_changed_at: datetime
    kinds: list[PendingChangeKind] = field(default_factory=list)
    ingredient_names: list[str] = field(default_factory=list)
    deleted: bool = False


async def pending_recipes(session: AsyncSession) -> list[PendingRecipe]:
    """The recipes with pending changes, the most recently changed first. Slug and title are
    the latest ones recorded."""
    rows = (await session.scalars(select(PendingChange).order_by(PendingChange.id))).all()
    by_recipe: dict[int, PendingRecipe] = {}
    for row in rows:
        item = by_recipe.setdefault(
            row.recipe_id,
            PendingRecipe(
                recipe_id=row.recipe_id,
                slug=row.recipe_slug,
                title=row.recipe_title,
                last_changed_at=row.created_at,
            ),
        )
        item.slug, item.title = row.recipe_slug, row.recipe_title
        item.last_changed_at = row.created_at
        kind = PendingChangeKind(row.kind)
        if kind not in item.kinds:
            item.kinds.append(kind)
        if row.ingredient_name and row.ingredient_name not in item.ingredient_names:
            item.ingredient_names.append(row.ingredient_name)
        if kind == PendingChangeKind.RECIPE_DELETED:
            item.deleted = True
    return sorted(by_recipe.values(), key=lambda item: item.last_changed_at, reverse=True)


async def latest_change_id(session: AsyncSession) -> int | None:
    result: int | None = await session.scalar(select(func.max(PendingChange.id)))
    return result


async def clear_up_to(session: AsyncSession, change_id: int) -> int:
    """Delete the pending changes a successful deploy published. Returns how many."""
    result = await session.execute(
        delete(PendingChange).where(PendingChange.id <= change_id).returning(PendingChange.id)
    )
    return len(result.all())


async def latest_run(session: AsyncSession) -> PublishRun | None:
    statement = select(PublishRun).order_by(PublishRun.id.desc()).limit(1)
    return (await session.scalars(statement)).one_or_none()
