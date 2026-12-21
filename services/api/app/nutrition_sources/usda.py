"""USDA FoodData Central client: searches foods and maps their nutrients to our 7 per 100 g.

The API key stays on the server; the browser only talks to our API (see app/api/nutrition_sources).

Nutrient ids come from the FoodData Central nutrient list (``foodNutrients[].nutrient.id`` in the
detail, ``nutrientId`` in the search results), checked against live responses:

====================  ======  =====  ==========================================
Our field             Id      Unit   Note
====================  ======  =====  ==========================================
kcal                  1008    kcal   "Energy". Some Foundation foods lack it
                      2047    kcal   "Energy (Atwater General Factors)"
                      2048    kcal   "Energy (Atwater Specific Factors)"
protein_g             1003    g
carbs_g               1005    g      "Carbohydrate, by difference"
fat_g                 1004    g      "Total lipid (fat)"
fiber_g               1079    g      "Fiber, total dietary"
sugar_g               2000    g      "Total Sugars"
sodium_mg             1093    mg     "Sodium, Na"
====================  ======  =====  ==========================================

Foundation and SR Legacy report every value per 100 g. A nutrient the food does not report is
``None``: it is never turned into a 0.
"""

import time
from collections import OrderedDict
from collections.abc import Callable, Iterable
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.schemas.nutrition_source import UsdaFood

BASE_URL = "https://api.nal.usda.gov/fdc/v1"
# Generic foods, not branded products. Foundation first: it is the newest and best documented.
DATA_TYPES = ("Foundation", "SR Legacy")
SEARCH_SIZE = 10

# First id that has a value wins, so the classic energy goes before the Atwater variants.
NUTRIENT_IDS: dict[str, tuple[int, ...]] = {
    "kcal": (1008, 2047, 2048),
    "protein_g": (1003,),
    "carbs_g": (1005,),
    "fat_g": (1004,),
    "fiber_g": (1079,),
    "sugar_g": (2000,),
    "sodium_mg": (1093,),
}
# The detail endpoint filters by nutrient *number*, not id.
_NUTRIENT_NUMBERS = ("208", "957", "958", "203", "205", "204", "291", "269", "307")


class UsdaError(Exception):
    """A failure talking to USDA, with a message that is safe to show and the HTTP status to use."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class NotConfiguredError(UsdaError):
    def __init__(self) -> None:
        super().__init__("USDA_API_KEY is not configured on the server.", 503)


class NotFoundError(UsdaError):
    def __init__(self, fdc_id: int) -> None:
        super().__init__(f"USDA has no food with fdc_id {fdc_id}.", 404)


class TtlCache[V]:
    """Small in-memory LRU cache whose entries expire."""

    def __init__(
        self, ttl_s: float, max_entries: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._ttl_s = ttl_s
        self._max_entries = max_entries
        self._clock = clock
        self._items: OrderedDict[str, tuple[float, V]] = OrderedDict()

    def get(self, key: str) -> V | None:
        entry = self._items.get(key)
        if entry is None:
            return None
        stored_at, value = entry
        if self._clock() - stored_at > self._ttl_s:
            del self._items[key]
            return None
        self._items.move_to_end(key)
        return value

    def put(self, key: str, value: V) -> None:
        self._items[key] = (self._clock(), value)
        self._items.move_to_end(key)
        while len(self._items) > self._max_entries:
            self._items.popitem(last=False)


def _amount(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    # Two decimals, like the database; a negative or non-finite value is not data.
    return round(amount, 2) if amount.is_finite() and amount >= 0 else None


def map_nutrients(amounts_by_id: dict[int, Decimal | None]) -> dict[str, Decimal | None]:
    """Pick our 7 nutrients out of ``{nutrient id: amount}``; missing ones stay None."""
    mapped: dict[str, Decimal | None] = {}
    for field, ids in NUTRIENT_IDS.items():
        mapped[field] = next(
            (amounts_by_id[i] for i in ids if amounts_by_id.get(i) is not None), None
        )
    return mapped


def _food(
    fdc_id: Any, description: Any, data_type: Any, amounts: dict[int, Decimal | None]
) -> UsdaFood:
    if not isinstance(fdc_id, int) or not isinstance(description, str):
        raise UsdaError("USDA sent a food in an unexpected format.", 502)
    return UsdaFood(
        fdc_id=fdc_id,
        description=description,
        data_type=data_type if isinstance(data_type, str) else "",
        **map_nutrients(amounts),
    )


def _from_search(item: Any) -> UsdaFood:
    amounts: dict[int, Decimal | None] = {}
    for nutrient in item.get("foodNutrients") or []:
        if isinstance(nutrient.get("nutrientId"), int):
            amounts[nutrient["nutrientId"]] = _amount(nutrient.get("value"))
    return _food(item.get("fdcId"), item.get("description"), item.get("dataType"), amounts)


def _from_detail(item: Any) -> UsdaFood:
    amounts: dict[int, Decimal | None] = {}
    for entry in item.get("foodNutrients") or []:
        nutrient = entry.get("nutrient") or {}
        if isinstance(nutrient.get("id"), int):
            amounts[nutrient["id"]] = _amount(entry.get("amount"))
    return _food(item.get("fdcId"), item.get("description"), item.get("dataType"), amounts)


def _normalize(query: str) -> str:
    return " ".join(query.lower().split())


class UsdaClient:
    def __init__(
        self,
        api_key: str | None,
        *,
        timeout_s: float = 10,
        cache_ttl_s: float = 3600,
        cache_max: int = 200,
        base_url: str = BASE_URL,
    ) -> None:
        self._api_key = api_key
        self._timeout_s = timeout_s
        self._base_url = base_url
        self._searches: TtlCache[list[UsdaFood]] = TtlCache(cache_ttl_s, cache_max)
        self._foods: TtlCache[UsdaFood] = TtlCache(cache_ttl_s, cache_max)

    async def search(self, query: str) -> list[UsdaFood]:
        key = _normalize(query)
        cached = self._searches.get(key)
        if cached is not None:
            return cached
        data = await self._get(
            "/foods/search",
            [("query", key), ("pageSize", str(SEARCH_SIZE))]
            + [("dataType", data_type) for data_type in DATA_TYPES],
        )
        items = data.get("foods") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise UsdaError("USDA sent an unexpected answer to the search.", 502)
        foods = [_from_search(item) for item in items if isinstance(item, dict)]
        # Stable sort: Foundation before SR Legacy, USDA's relevance order inside each type.
        foods.sort(
            key=lambda food: (
                DATA_TYPES.index(food.data_type) if food.data_type in DATA_TYPES else 99
            )
        )
        self._searches.put(key, foods)
        return foods

    async def get_food(self, fdc_id: int) -> UsdaFood:
        key = str(fdc_id)
        cached = self._foods.get(key)
        if cached is not None:
            return cached
        data = await self._get(
            f"/food/{fdc_id}", [("nutrients", number) for number in _NUTRIENT_NUMBERS], fdc_id
        )
        if not isinstance(data, dict):
            raise UsdaError("USDA sent an unexpected answer.", 502)
        food = _from_detail(data)
        self._foods.put(key, food)
        return food

    async def _get(
        self, path: str, params: Iterable[tuple[str, str]], fdc_id: int | None = None
    ) -> Any:
        if not self._api_key:
            raise NotConfiguredError
        try:
            async with httpx.AsyncClient(timeout=self._timeout_s) as client:
                response = await client.get(
                    self._base_url + path, params=list(params), headers={"X-Api-Key": self._api_key}
                )
        except httpx.TimeoutException as error:
            raise UsdaError("USDA took too long to answer. Try again.", 504) from error
        except httpx.HTTPError as error:
            raise UsdaError("USDA could not be reached. Try again.", 502) from error

        if response.status_code == 404 and fdc_id is not None:
            raise NotFoundError(fdc_id)
        if response.status_code in (401, 403):
            raise UsdaError("USDA rejected the API key: it is invalid or disabled.", 502)
        if response.status_code == 429:
            raise UsdaError("USDA request limit reached. Wait a while and try again.", 429)
        if response.status_code >= 500:
            raise UsdaError("USDA is not available right now. Try again later.", 502)
        if response.status_code != 200:
            raise UsdaError(f"USDA answered with an unexpected status {response.status_code}.", 502)
        try:
            return response.json()
        except ValueError as error:
            raise UsdaError("USDA sent an answer that is not JSON.", 502) from error
