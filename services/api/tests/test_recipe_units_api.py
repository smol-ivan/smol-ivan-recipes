"""Integration tests for amounts given in display units, converted to grams by the API, and for
the nutrition preview."""

from typing import Any

import httpx

from tests.test_recipes_api import _create, _recipe


def _line(ingredient_id: int, **fields: Any) -> dict[str, Any]:
    return {"ingredient_id": ingredient_id, **fields}


def _unit_error(response: httpx.Response) -> dict[str, Any]:
    assert response.status_code == 422, response.text
    [error] = response.json()["detail"]
    assert error["type"] == "unit_conversion"
    detail: dict[str, Any] = error
    return detail


async def test_create_converts_display_units_to_grams(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    body = _recipe(
        ingredient_ids,
        ingredients=[
            # Per-unit conversion: 2 filetes x 200 g.
            _line(ingredient_ids["salmón"], display_quantity=2, display_unit="filete"),
            # Density: 45 ml x 1.082 g/ml = 48.69 g.
            _line(ingredient_ids["salsa de soya"], display_quantity=45, display_unit="ml"),
            # Unit names ignore case and spaces; mass units convert directly.
            _line(ingredient_ids["ajo"], display_quantity=1.5, display_unit=" Diente "),
            _line(ingredient_ids["ajo"], display_quantity=0.01, display_unit="kg"),
        ],
    )

    recipe = await _create(client, body)

    assert [line["quantity_g"] for line in recipe["ingredients"]] == [400, 48.69, 4.5, 10]
    # The display amount is kept as written.
    assert recipe["ingredients"][2]["display_quantity"] == 1.5
    assert recipe["ingredients"][2]["display_unit"] == " Diente "
    # Same lines as the reference recipe in test_recipes_api, plus 14.5 g of garlic that counts
    # this time: 858 kcal + 149 * 0.145 = 857.8 + 21.6 = 879.4 -> 879.
    assert recipe["nutrition"]["total"]["kcal"] == 879


async def test_quantity_g_wins_over_display_units(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    body = _recipe(
        ingredient_ids,
        ingredients=[
            _line(
                ingredient_ids["ajo"],
                quantity_g=5,
                display_quantity=1,
                display_unit="unidad-sin-conversion",
            )
        ],
    )

    recipe = await _create(client, body)

    assert recipe["ingredients"][0]["quantity_g"] == 5


async def test_unknown_unit_names_the_ingredient_and_unit(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    body = _recipe(
        ingredient_ids,
        ingredients=[
            _line(ingredient_ids["salmón"], quantity_g=400),
            _line(ingredient_ids["ajo"], display_quantity=2, display_unit="taza"),
        ],
    )

    error = _unit_error(await client.post("/recipes", json=body))

    assert error["loc"] == ["body", "ingredients", 1, "display_unit"]
    assert error["ctx"] == {
        "ingredient_id": ingredient_ids["ajo"],
        "ingredient_name": "ajo",
        "unit": "taza",
    }
    assert "'ajo'" in error["msg"]
    assert "'taza'" in error["msg"]
    assert (await client.get("/recipes/salmon-con-soya")).status_code == 404


async def test_volume_without_density_is_rejected(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    body = _recipe(
        ingredient_ids,
        ingredients=[_line(ingredient_ids["salmón"], display_quantity=100, display_unit="ml")],
    )

    error = _unit_error(await client.post("/recipes", json=body))

    assert error["ctx"]["ingredient_name"] == "salmón"
    assert "density" in error["msg"]


async def test_a_line_needs_grams_or_a_display_amount(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    garlic = ingredient_ids["ajo"]
    for line in (
        _line(garlic),
        _line(garlic, display_quantity=2),
        _line(garlic, display_unit="diente"),
    ):
        response = await client.post("/recipes", json=_recipe(ingredient_ids, ingredients=[line]))
        assert response.status_code == 422, line
        assert response.json()["detail"][0]["type"] == "value_error", line


async def test_patch_converts_display_units(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _create(client, _recipe(ingredient_ids))

    response = await client.patch(
        "/recipes/salmon-con-soya",
        json={
            "ingredients": [
                _line(ingredient_ids["ajo"], display_quantity=1, display_unit="cabeza"),
            ]
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["ingredients"][0]["quantity_g"] == 40


async def test_patch_with_unknown_unit_changes_nothing(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _create(client, _recipe(ingredient_ids))

    response = await client.patch(
        "/recipes/salmon-con-soya",
        json={
            "title": "Otro título",
            "ingredients": [
                _line(ingredient_ids["ajo"], display_quantity=1, display_unit="puñado")
            ],
        },
    )

    error = _unit_error(response)
    assert error["loc"] == ["body", "ingredients", 0, "display_unit"]
    recipe = (await client.get("/recipes/salmon-con-soya")).json()
    assert recipe["title"] == "Salmón con soya"
    assert len(recipe["ingredients"]) == 3


# --- Nutrition preview ---------------------------------------------------------------------


async def test_preview_matches_the_saved_recipe(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    body = _recipe(ingredient_ids)

    response = await client.post(
        "/recipes/nutrition-preview",
        json={"servings": body["servings"], "ingredients": body["ingredients"]},
    )

    assert response.status_code == 200, response.text
    preview = response.json()
    saved = await _create(client, body)
    assert preview["nutrition"] == saved["nutrition"]
    assert preview["quantities_g"] == [400, 48.69, 3]


async def test_preview_converts_units_and_saves_nothing(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    response = await client.post(
        "/recipes/nutrition-preview",
        json={
            "servings": 4,
            "ingredients": [
                _line(ingredient_ids["salmón"], display_quantity=1, display_unit="filete"),
                _line(
                    ingredient_ids["ajo"],
                    display_quantity=2,
                    display_unit="diente",
                    discarded=True,
                ),
            ],
        },
    )

    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["quantities_g"] == [200, 6]
    # Salmon 200 g: 208 * 2 = 416 kcal, 104 per serving; the discarded garlic does not count.
    assert preview["nutrition"]["total"]["kcal"] == 416
    assert preview["nutrition"]["per_serving"]["kcal"] == 104
    assert (await client.get("/recipes", params={"status": ["draft", "published"]})).json() == []


async def test_preview_without_ingredients_is_zero(client: httpx.AsyncClient) -> None:
    response = await client.post("/recipes/nutrition-preview", json={"servings": 2})

    assert response.status_code == 200, response.text
    assert response.json()["quantities_g"] == []
    assert response.json()["nutrition"]["per_serving"]["kcal"] == 0


async def test_preview_rejects_unknown_units_and_ingredients(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    unit = await client.post(
        "/recipes/nutrition-preview",
        json={
            "servings": 1,
            "ingredients": [_line(ingredient_ids["ajo"], display_quantity=1, display_unit="taza")],
        },
    )
    unknown = await client.post(
        "/recipes/nutrition-preview",
        json={"servings": 1, "ingredients": [_line(999_999, quantity_g=10)]},
    )
    no_servings = await client.post("/recipes/nutrition-preview", json={"servings": 0})

    assert _unit_error(unit)["ctx"]["unit"] == "taza"
    assert unknown.status_code == 422
    assert "999999" in unknown.json()["detail"]
    assert no_servings.status_code == 422
