"""USDA FoodData Central client and /nutrition-sources endpoints, with USDA's answers mocked."""

from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr

from app.config import Settings, get_settings
from app.main import create_app
from app.nutrition_sources.usda import BASE_URL, TtlCache, UsdaClient, map_nutrients

SEARCH_URL = f"{BASE_URL}/foods/search"
SECRET = "super-secret-usda-key"


def _search_nutrient(nutrient_id: int, value: float) -> dict[str, Any]:
    return {"nutrientId": nutrient_id, "value": value}


def _search_item(fdc_id: int, description: str, data_type: str, *nutrients: Any) -> dict[str, Any]:
    return {
        "fdcId": fdc_id,
        "description": description,
        "dataType": data_type,
        "foodNutrients": [_search_nutrient(i, v) for i, v in nutrients],
    }


# SR Legacy lists the classic energy (1008). Foundation "Tomato, roma" has only the Atwater
# variants and no sugars.
SR_TOMATO = _search_item(
    170457,
    "Tomatoes, red, ripe, raw",
    "SR Legacy",
    (1008, 18),
    (1003, 0.88),
    (1005, 3.92),
    (1004, 0.2),
    (1079, 1.2),
    (2000, 2.63),
    (1093, 5),
    (1051, 94.5),  # water: not one of ours
)
FOUNDATION_TOMATO = _search_item(
    1999634,
    "Tomato, roma",
    "Foundation",
    (2047, 21.9574),
    (2048, 20.5),
    (1003, 0.7),
    (1005, 3.3),
    (1004, 0.3),
    (1079, 1.5),
    (1093, 0),
)


@pytest.fixture
def settings() -> Settings:
    return Settings(usda_api_key=SecretStr(SECRET))


@pytest.fixture
async def usda_client(settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    # No database here: the app is only used for its USDA routes.
    app: FastAPI = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def test_map_nutrients_prefers_classic_energy_then_atwater() -> None:
    both = map_nutrients({1008: Decimal(10), 2047: Decimal(20), 2048: Decimal(30)})
    assert both["kcal"] == 10
    assert map_nutrients({2047: Decimal(20), 2048: Decimal(30)})["kcal"] == 20
    assert map_nutrients({2048: Decimal(30)})["kcal"] == 30
    # A classic energy that is present but unreadable falls through to the next one.
    assert map_nutrients({1008: None, 2047: Decimal(20)})["kcal"] == 20


def test_missing_nutrients_are_none_not_zero() -> None:
    mapped = map_nutrients({1003: Decimal(5)})
    assert mapped["protein_g"] == 5
    assert all(mapped[f] is None for f in ("kcal", "carbs_g", "fat_g", "fiber_g", "sugar_g"))
    assert mapped["sodium_mg"] is None


def test_a_real_zero_is_kept() -> None:
    assert map_nutrients({1093: Decimal(0)})["sodium_mg"] == 0


@respx.mock
async def test_search_maps_nutrients_and_puts_foundation_first(
    usda_client: httpx.AsyncClient,
) -> None:
    route = respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(200, json={"foods": [SR_TOMATO, FOUNDATION_TOMATO]})
    )
    response = await usda_client.get("/nutrition-sources/usda/search", params={"q": "Tomato"})

    assert response.status_code == 200
    foods = response.json()["foods"]
    assert [f["fdc_id"] for f in foods] == [1999634, 170457]
    foundation, legacy = foods
    assert foundation["kcal"] == 21.96  # Atwater general factors
    assert foundation["sugar_g"] is None  # not reported: null, not 0
    assert foundation["sodium_mg"] == 0  # reported as 0: kept
    assert legacy["kcal"] == 18 and legacy["sugar_g"] == 2.63
    assert foundation["data_type"] == "Foundation"

    request = route.calls.last.request
    assert request.url.params.get_list("dataType") == ["Foundation", "SR Legacy"]
    assert request.url.params["query"] == "tomato"
    assert request.headers["x-api-key"] == SECRET
    assert SECRET not in response.text


@respx.mock
async def test_repeated_search_is_served_from_the_cache(usda_client: httpx.AsyncClient) -> None:
    route = respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(200, json={"foods": [SR_TOMATO]})
    )
    for text in ("tomato", "Tomato", "  TOMATO "):
        assert (
            await usda_client.get("/nutrition-sources/usda/search", params={"q": text})
        ).status_code == 200
    assert route.call_count == 1
    await usda_client.get("/nutrition-sources/usda/search", params={"q": "onion"})
    assert route.call_count == 2


@respx.mock
async def test_detail_maps_the_full_food_format(usda_client: httpx.AsyncClient) -> None:
    def entry(nutrient_id: int, amount: float) -> dict[str, Any]:
        return {"nutrient": {"id": nutrient_id, "unitName": "g"}, "amount": amount}

    route = respx.get(f"{BASE_URL}/food/1999634").mock(
        return_value=httpx.Response(
            200,
            json={
                "fdcId": 1999634,
                "description": "Tomato, roma",
                "dataType": "Foundation",
                "foodNutrients": [entry(2047, 22), entry(1003, 0.7), {"nutrient": {"id": 1093}}],
            },
        )
    )
    response = await usda_client.get("/nutrition-sources/usda/1999634")

    assert response.status_code == 200
    body = response.json()
    assert body["kcal"] == 22 and body["protein_g"] == 0.7
    assert body["sodium_mg"] is None  # an entry without amount is no data
    assert body["fat_g"] is None
    assert "208" in route.calls.last.request.url.params.get_list("nutrients")


@respx.mock
async def test_unknown_food_is_404(usda_client: httpx.AsyncClient) -> None:
    respx.get(f"{BASE_URL}/food/1").mock(return_value=httpx.Response(404))
    response = await usda_client.get("/nutrition-sources/usda/1")
    assert response.status_code == 404
    assert "fdc_id 1" in response.json()["detail"]


@pytest.mark.parametrize(
    ("usda_response", "status", "fragment"),
    [
        (httpx.Response(403, json={"error": {"code": "API_KEY_INVALID"}}), 502, "rejected"),
        (httpx.Response(401), 502, "rejected"),
        (httpx.Response(429, json={"error": {"code": "OVER_RATE_LIMIT"}}), 429, "limit"),
        (httpx.Response(500), 502, "not available"),
        (httpx.Response(200, text="<html>"), 502, "not JSON"),
        (httpx.Response(200, json={"unexpected": True}), 502, "unexpected"),
        (httpx.Response(418), 502, "418"),
    ],
)
@respx.mock
async def test_usda_failures_become_clear_errors(
    usda_client: httpx.AsyncClient, usda_response: httpx.Response, status: int, fragment: str
) -> None:
    respx.get(SEARCH_URL).mock(return_value=usda_response)
    response = await usda_client.get("/nutrition-sources/usda/search", params={"q": "tomato"})
    assert response.status_code == status
    assert fragment in response.json()["detail"]
    assert SECRET not in response.text


@respx.mock
async def test_timeout_and_network_errors(usda_client: httpx.AsyncClient) -> None:
    respx.get(SEARCH_URL).mock(side_effect=httpx.ReadTimeout("slow"))
    slow = await usda_client.get("/nutrition-sources/usda/search", params={"q": "tomato"})
    assert slow.status_code == 504 and "too long" in slow.json()["detail"]

    respx.get(SEARCH_URL).mock(side_effect=httpx.ConnectError("down"))
    down = await usda_client.get("/nutrition-sources/usda/search", params={"q": "tomato"})
    assert down.status_code == 502 and "reached" in down.json()["detail"]


@respx.mock
async def test_failures_are_not_cached(usda_client: httpx.AsyncClient) -> None:
    route = respx.get(SEARCH_URL).mock(
        side_effect=[httpx.Response(429), httpx.Response(200, json={"foods": [SR_TOMATO]})]
    )
    first = await usda_client.get("/nutrition-sources/usda/search", params={"q": "tomato"})
    second = await usda_client.get("/nutrition-sources/usda/search", params={"q": "tomato"})
    assert (first.status_code, second.status_code) == (429, 200)
    assert route.call_count == 2


@respx.mock
async def test_without_a_key_it_says_so_and_never_calls_usda() -> None:
    no_key = Settings(usda_api_key=None)
    app = create_app(no_key)
    app.dependency_overrides[get_settings] = lambda: no_key
    route = respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json={"foods": []}))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/nutrition-sources/usda/search", params={"q": "tomato"})
    assert response.status_code == 503
    assert "USDA_API_KEY" in response.json()["detail"]
    assert not route.called


async def test_short_queries_are_rejected(usda_client: httpx.AsyncClient) -> None:
    response = await usda_client.get("/nutrition-sources/usda/search", params={"q": "a"})
    assert response.status_code == 422


def test_cache_expires_and_evicts_the_oldest() -> None:
    now = [0.0]
    cache: TtlCache[int] = TtlCache(ttl_s=10, max_entries=2, clock=lambda: now[0])
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1  # a is now the most recent
    cache.put("c", 3)  # evicts b
    assert cache.get("b") is None and cache.get("c") == 3
    now[0] = 11
    assert cache.get("a") is None


async def test_client_without_key_raises() -> None:
    from app.nutrition_sources.usda import NotConfiguredError

    with pytest.raises(NotConfiguredError):
        await UsdaClient(None).search("tomato")
