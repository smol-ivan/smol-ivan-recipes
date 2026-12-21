from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse

from app.auth import UNAUTHORIZED, require_user
from app.db import SessionDep
from app.models.enums import IngredientSource
from app.repositories import ConflictError
from app.repositories import ingredients as repo
from app.schemas.ingredient import (
    IngredientCreate,
    IngredientInUse,
    IngredientRead,
    IngredientUpdate,
)

router = APIRouter(
    prefix="/ingredients",
    tags=["ingredients"],
    dependencies=[Depends(require_user)],
    responses=UNAUTHORIZED,
)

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
    source: Annotated[
        list[IngredientSource] | None,
        Query(description="Only ingredients from these sources. Repeat it to allow several."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[IngredientRead]:
    """List ingredients by name, optionally filtered by a search text and by source."""
    ingredients = await repo.search_ingredients(
        session, q, limit=limit, offset=offset, sources=[s.value for s in source or []]
    )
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


@router.delete(
    "/{ingredient_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **_NOT_FOUND,
        status.HTTP_409_CONFLICT: {
            "model": IngredientInUse,
            "description": "Recipes still use the ingredient; they are listed in `recipes`.",
        },
    },
)
async def delete_ingredient(ingredient_id: int, session: SessionDep) -> Response:
    """Delete an ingredient that no recipe uses. If some do, nothing is deleted and the
    response is 409 with those recipes."""
    ingredient = await repo.get_ingredient(session, ingredient_id)
    if ingredient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ingredient not found")
    using = await repo.delete_ingredient(session, ingredient)
    if using:
        body = IngredientInUse(detail=f"{len(using)} recipe(s) use this ingredient", recipes=using)
        return JSONResponse(body.model_dump(), status_code=status.HTTP_409_CONFLICT)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
