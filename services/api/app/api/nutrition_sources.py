import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from app.auth import UNAUTHORIZED, require_user
from app.config import Settings, get_settings
from app.nutrition_sources.usda import UsdaClient, UsdaError
from app.schemas.nutrition_source import UsdaFood, UsdaSearchResponse

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/nutrition-sources",
    tags=["nutrition-sources"],
    dependencies=[Depends(require_user)],
    responses=UNAUTHORIZED,
)

_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"description": "USDA has no such food."},
    429: {"description": "USDA request limit reached."},
    502: {"description": "USDA rejected the key, failed or sent something unexpected."},
    503: {"description": "USDA_API_KEY is not configured."},
    504: {"description": "USDA did not answer in time."},
}


def get_usda_client(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> UsdaClient:
    """One client per app, so its cache of recent searches lives between requests."""
    client: UsdaClient | None = getattr(request.app.state, "usda_client", None)
    if client is None:
        key = settings.usda_api_key.get_secret_value() if settings.usda_api_key else None
        client = UsdaClient(
            key,
            timeout_s=settings.usda_timeout_s,
            cache_ttl_s=settings.usda_cache_ttl_s,
            cache_max=settings.usda_cache_max,
        )
        request.app.state.usda_client = client
    return client


UsdaDep = Annotated[UsdaClient, Depends(get_usda_client)]


def _http_error(error: UsdaError) -> HTTPException:
    logger.warning("USDA request failed (%s): %s", error.status_code, error.message)
    return HTTPException(error.status_code, detail=error.message)


@router.get("/usda/search", response_model=UsdaSearchResponse, responses=_ERRORS)
async def search_usda(
    usda: UsdaDep,
    q: Annotated[
        str,
        Query(min_length=2, max_length=100, description="Food name, in English: tomato."),
    ],
) -> UsdaSearchResponse:
    """Search generic foods (Foundation and SR Legacy) with their nutrients per 100 g."""
    try:
        foods = await usda.search(q)
    except UsdaError as error:
        raise _http_error(error) from error
    return UsdaSearchResponse(query=q.strip(), foods=foods)


@router.get("/usda/{fdc_id}", response_model=UsdaFood, responses=_ERRORS)
async def get_usda_food(usda: UsdaDep, fdc_id: Annotated[int, Path(ge=1)]) -> UsdaFood:
    """One USDA food with its nutrients per 100 g."""
    try:
        return await usda.get_food(fdc_id)
    except UsdaError as error:
        raise _http_error(error) from error
