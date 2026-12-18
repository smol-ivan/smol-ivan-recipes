from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Response, status

from app.db import SessionDep
from app.models.enums import RecipeCategory, RecipeRole, RecipeStatus
from app.repositories import ConflictError, InvalidReferenceError
from app.repositories import recipes as repo
from app.schemas.recipe import RecipeCreate, RecipeDetail, RecipeSummary, RecipeUpdate

router = APIRouter(prefix="/recipes", tags=["recipes"])

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    status.HTTP_404_NOT_FOUND: {"description": "No recipe has this slug."}
}
_CONFLICT: dict[int | str, dict[str, Any]] = {
    status.HTTP_409_CONFLICT: {"description": "Another recipe already has this slug."}
}


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail="Recipe not found")


def _http_error(error: ConflictError | InvalidReferenceError) -> HTTPException:
    if isinstance(error, ConflictError):
        return HTTPException(status.HTTP_409_CONFLICT, detail=str(error))
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))


@router.get("", response_model=list[RecipeSummary])
async def list_recipes(
    session: SessionDep,
    category: RecipeCategory | None = None,
    role: RecipeRole | None = None,
    tag: Annotated[str | None, Query(description="Tag name, ignoring case.")] = None,
    status_: Annotated[
        RecipeStatus,
        Query(alias="status", description="Only published recipes unless asked otherwise."),
    ] = RecipeStatus.PUBLISHED,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[RecipeSummary]:
    """List recipes, newest first. Nutrition is only in the detail view."""
    recipes = await repo.list_recipes(
        session,
        category=category,
        role=role,
        tag=tag,
        status=status_,
        limit=limit,
        offset=offset,
    )
    return [repo.to_summary(recipe) for recipe in recipes]


@router.get("/{slug}", response_model=RecipeDetail, responses=_NOT_FOUND)
async def get_recipe(slug: str, session: SessionDep) -> RecipeDetail:
    """A recipe with its ingredients, steps, notes and its nutrition, total and per serving."""
    recipe = await repo.get_recipe(session, slug)
    if recipe is None:
        raise _not_found()
    return repo.to_detail(recipe)


@router.post(
    "",
    response_model=RecipeDetail,
    status_code=status.HTTP_201_CREATED,
    responses={
        **_CONFLICT,
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Invalid body, or an ingredient id that does not exist."
        },
    },
)
async def create_recipe(data: RecipeCreate, session: SessionDep) -> RecipeDetail:
    """Create a recipe. Ingredients must already exist (see ``POST /ingredients``)."""
    try:
        recipe = await repo.create_recipe(session, data)
    except (ConflictError, InvalidReferenceError) as error:
        raise _http_error(error) from error
    return repo.to_detail(recipe)


@router.patch("/{slug}", response_model=RecipeDetail, responses={**_NOT_FOUND, **_CONFLICT})
async def update_recipe(slug: str, data: RecipeUpdate, session: SessionDep) -> RecipeDetail:
    """Update some fields of a recipe. A list field, when sent, replaces the whole list."""
    recipe = await repo.get_recipe(session, slug)
    if recipe is None:
        raise _not_found()
    try:
        recipe = await repo.update_recipe(session, recipe, data)
    except (ConflictError, InvalidReferenceError) as error:
        raise _http_error(error) from error
    return repo.to_detail(recipe)


@router.delete("/{slug}", status_code=status.HTTP_204_NO_CONTENT, responses=_NOT_FOUND)
async def delete_recipe(slug: str, session: SessionDep) -> Response:
    """Delete a recipe with its ingredients list, steps, notes and tag links."""
    if not await repo.delete_recipe(session, slug):
        raise _not_found()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
