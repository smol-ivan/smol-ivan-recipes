from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.auth import UNAUTHORIZED, OptionalUser, require_user
from app.config import Settings, get_settings
from app.db import SessionDep
from app.models.enums import RecipeCategory, RecipeRole, RecipeStatus
from app.repositories import ConflictError, InvalidReferenceError, UnitConversionFailed
from app.repositories import recipes as repo
from app.schemas.recipe import (
    NutritionPreview,
    NutritionPreviewIn,
    RecipeCreate,
    RecipeDetail,
    RecipeSummary,
    RecipeUpdate,
)

router = APIRouter(prefix="/recipes", tags=["recipes"])

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    status.HTTP_404_NOT_FOUND: {"description": "No recipe has this slug."}
}
_CONFLICT: dict[int | str, dict[str, Any]] = {
    status.HTTP_409_CONFLICT: {"description": "Another recipe already has this slug."}
}
_INVALID_INGREDIENTS: dict[int | str, dict[str, Any]] = {
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "description": (
            "Invalid body, an ingredient id that does not exist, or an amount whose unit has no "
            "conversion to grams for that ingredient. A unit error has the usual validation "
            "shape, with type 'unit_conversion', the location of the line's display_unit and "
            "ctx.ingredient_id, ctx.ingredient_name and ctx.unit."
        )
    }
}


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail="Recipe not found")


def _http_error(
    error: ConflictError | InvalidReferenceError | UnitConversionFailed,
) -> HTTPException:
    if isinstance(error, ConflictError):
        return HTTPException(status.HTTP_409_CONFLICT, detail=str(error))
    if isinstance(error, UnitConversionFailed):
        # Same shape as FastAPI's own validation errors, so a client can show it on the line.
        return HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=[
                {
                    "type": "unit_conversion",
                    "loc": ["body", "ingredients", error.index, "display_unit"],
                    "msg": str(error),
                    "input": error.unit,
                    "ctx": {
                        "ingredient_id": error.ingredient_id,
                        "ingredient_name": error.ingredient_name,
                        "unit": error.unit,
                    },
                }
            ],
        )
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))


_ApiErrors = (ConflictError, InvalidReferenceError, UnitConversionFailed)


def _published_only(settings: Settings, user: object) -> bool:
    """Drafts stay hidden from anonymous requests when PUBLISHED_ONLY is set (D79)."""
    return settings.published_only and user is None


_PUBLIC_READ: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {
        "description": "A token was sent but it is invalid or expired (no token is fine)."
    }
}


@router.get("", response_model=list[RecipeSummary], responses=_PUBLIC_READ)
async def list_recipes(
    session: SessionDep,
    category: RecipeCategory | None = None,
    role: RecipeRole | None = None,
    tag: Annotated[str | None, Query(description="Tag name, ignoring case.")] = None,
    status_: Annotated[
        list[RecipeStatus] | None,
        Query(
            alias="status",
            description=(
                "Statuses to list; repeat it for several (?status=draft&status=published). "
                "Only published recipes when left out."
            ),
        ),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    *,
    settings: Annotated[Settings, Depends(get_settings)],
    user: OptionalUser,
) -> list[RecipeSummary]:
    """List recipes, newest first. Nutrition is only in the detail view. Without a token, only
    published recipes may be listed when the API serves published ones only (PUBLISHED_ONLY);
    a valid access token lists drafts too."""
    if _published_only(settings, user) and any(s != RecipeStatus.PUBLISHED for s in status_ or []):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Only published recipes are available without authentication",
        )
    recipes = await repo.list_recipes(
        session,
        category=category,
        role=role,
        tag=tag,
        statuses=status_ or [RecipeStatus.PUBLISHED],
        limit=limit,
        offset=offset,
    )
    return [repo.to_summary(recipe) for recipe in recipes]


@router.get("/{slug}", response_model=RecipeDetail, responses={**_NOT_FOUND, **_PUBLIC_READ})
async def get_recipe(
    slug: str,
    session: SessionDep,
    settings: Annotated[Settings, Depends(get_settings)],
    user: OptionalUser,
) -> RecipeDetail:
    """A recipe with its ingredients, steps, notes and its nutrition, total and per serving. A
    draft needs a valid access token when PUBLISHED_ONLY is set (404 otherwise)."""
    recipe = await repo.get_recipe(session, slug)
    if recipe is None or (
        _published_only(settings, user) and recipe.status != RecipeStatus.PUBLISHED
    ):
        raise _not_found()
    return repo.to_detail(recipe)


@router.post(
    "",
    response_model=RecipeDetail,
    status_code=status.HTTP_201_CREATED,
    responses={**UNAUTHORIZED, **_CONFLICT, **_INVALID_INGREDIENTS},
    dependencies=[Depends(require_user)],
)
async def create_recipe(data: RecipeCreate, session: SessionDep) -> RecipeDetail:
    """Create a recipe. Ingredients must already exist (see ``POST /ingredients``). A line
    without ``quantity_g`` gets it from ``display_quantity`` and ``display_unit``."""
    try:
        recipe = await repo.create_recipe(session, data)
    except _ApiErrors as error:
        raise _http_error(error) from error
    return repo.to_detail(recipe)


@router.post(
    "/nutrition-preview",
    response_model=NutritionPreview,
    responses={**UNAUTHORIZED, **_INVALID_INGREDIENTS},
    dependencies=[Depends(require_user)],
)
async def preview_nutrition(data: NutritionPreviewIn, session: SessionDep) -> NutritionPreview:
    """Nutrition that a recipe with these servings and ingredients would have, computed as for a
    saved one (units converted the same way). Saves nothing: for live feedback while editing."""
    try:
        return await repo.preview_nutrition(session, data)
    except (InvalidReferenceError, UnitConversionFailed) as error:
        raise _http_error(error) from error


@router.patch(
    "/{slug}",
    response_model=RecipeDetail,
    responses={**UNAUTHORIZED, **_NOT_FOUND, **_CONFLICT, **_INVALID_INGREDIENTS},
    dependencies=[Depends(require_user)],
)
async def update_recipe(slug: str, data: RecipeUpdate, session: SessionDep) -> RecipeDetail:
    """Update some fields of a recipe. A list field, when sent, replaces the whole list."""
    recipe = await repo.get_recipe(session, slug)
    if recipe is None:
        raise _not_found()
    try:
        recipe = await repo.update_recipe(session, recipe, data)
    except _ApiErrors as error:
        raise _http_error(error) from error
    return repo.to_detail(recipe)


@router.delete(
    "/{slug}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**UNAUTHORIZED, **_NOT_FOUND},
    dependencies=[Depends(require_user)],
)
async def delete_recipe(slug: str, session: SessionDep) -> Response:
    """Delete a recipe with its ingredients list, steps, notes and tag links."""
    if not await repo.delete_recipe(session, slug):
        raise _not_found()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
