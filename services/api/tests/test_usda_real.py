"""Calls the real USDA FoodData Central. Off by default: RUN_USDA_TESTS=1 and a USDA_API_KEY."""

import os

import pytest

from app.config import Settings
from app.nutrition_sources.usda import UsdaClient

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_USDA_TESTS") != "1", reason="set RUN_USDA_TESTS=1 to call USDA"
)


async def test_real_search_and_detail() -> None:
    key = Settings().usda_api_key
    assert key is not None, "USDA_API_KEY is not set"
    client = UsdaClient(key.get_secret_value())

    foods = await client.search("tomato")
    assert foods
    assert {food.data_type for food in foods} <= {"Foundation", "SR Legacy"}
    assert all(food.kcal is not None for food in foods[:3])

    detail = await client.get_food(foods[0].fdc_id)
    assert detail.fdc_id == foods[0].fdc_id
    assert detail.protein_g is not None
