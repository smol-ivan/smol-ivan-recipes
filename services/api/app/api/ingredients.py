from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, status

from app.db import SessionDep
from app.repositories import ConflictError
from app.repositories import ingredients as repo
from app.schemas.ingredient import IngredientCreate, IngredientRead, IngredientUpdate

router = APIRouter(prefix="/ingredients", tags=["ingredients"])

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    status.HTTP_404_NOT_FOUND: {"description": "No ingredient has this id."}
}
_CONFLICT: dict[int | str, dict[str, Any]] = {
    status.HTTP_409_CONFLICT: {"description": "Another ingredient has this name."}
}


@router.get("", response_model=list[IngredientRead])
async def list_ingredients(
    session: SessionDep,
    q: Annotated[
        str | None,
        Query(
            max_length=100,
            description="Text to find in the name or an alias, ignoring case and accents.",
        ),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[IngredientRead]:
    """List ingredients by name, optionally filtered by a search text."""
    ingredients = await repo.search_ingredients(session, q, limit=limit, offset=offset)
    return [IngredientRead.model_validate(ingredient) for ingredient in ingredients]


@router.post(
    "", response_model=IngredientRead, status_code=status.HTTP_201_CREATED, responses=_CONFLICT
)
async def create_ingredient(data: IngredientCreate, session: SessionDep) -> IngredientRead:
    """Create an ingredient with its nutrients per 100 g and its unit conversions."""
    try:
        ingredient = await repo.create_ingredient(session, data)
    except ConflictError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    return IngredientRead.model_validate(ingredient)


@router.patch(
    "/{ingredient_id}", response_model=IngredientRead, responses={**_NOT_FOUND, **_CONFLICT}
)
async def update_ingredient(
    ingredient_id: int, data: IngredientUpdate, session: SessionDep
) -> IngredientRead:
    """Update some fields. ``unit_conversions``, when sent, replaces the whole list."""
    ingredient = await repo.get_ingredient(session, ingredient_id)
    if ingredient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ingredient not found")
    try:
        ingredient = await repo.update_ingredient(session, ingredient, data)
    except ConflictError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    return IngredientRead.model_validate(ingredient)
