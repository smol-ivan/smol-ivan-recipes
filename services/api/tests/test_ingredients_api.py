"""Integration tests for /ingredients against a real Postgres."""

from typing import Any

import httpx

SALMON: dict[str, Any] = {
    "name": "salmón",
    "aliases": ["salmón del Atlántico", "filete de salmón"],
    "category": "pescado",
    "kcal": 208,
    "protein_g": 20.42,
    "carbs_g": 0,
    "fat_g": 13.42,
    "fiber_g": 0,
    "sugar_g": 0,
    "sodium_mg": 59,
    "source": "usda",
    "source_id": "175167",
    "unit_conversions": [{"unit": "filete", "grams": 200}],
}

GARLIC: dict[str, Any] = {
    "name": "ajo",
    "aliases": ["Ajo morado"],
    "category": "verdura",
    "kcal": 149,
    "protein_g": 6.36,
    "carbs_g": 33.06,
    "fat_g": 0.5,
    "fiber_g": 2.1,
    "sugar_g": 1,
    "sodium_mg": 17,
    "source": "usda",
    "source_id": "169230",
    "unit_conversions": [{"unit": "diente", "grams": 3}, {"unit": "cabeza", "grams": 40}],
}

SOY_SAUCE: dict[str, Any] = {
    "name": "salsa de soya",
    "aliases": ["shoyu"],
    "category": "condimento",
    "kcal": 53,
    "protein_g": 8.14,
    "carbs_g": 4.93,
    "fat_g": 0.57,
    "fiber_g": 0.8,
    "sugar_g": 0.4,
    "sodium_mg": 5493,
    "density_g_per_ml": 1.082,
    "source": "usda",
    "source_id": "174277",
}


async def _create(client: httpx.AsyncClient, body: dict[str, Any]) -> dict[str, Any]:
    response = await client.post("/ingredients", json=body)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


async def test_create_ingredient_returns_it_with_numbers(client: httpx.AsyncClient) -> None:
    created = await _create(client, SALMON)

    assert created["id"] > 0
    assert created["name"] == "salmón"
    assert created["protein_g"] == 20.42
    assert created["density_g_per_ml"] is None
    assert created["unit_conversions"] == [{"unit": "filete", "grams": 200}]


async def test_numeric_fields_are_json_numbers(client: httpx.AsyncClient) -> None:
    await _create(client, SOY_SAUCE)
    await _create(client, GARLIC)

    response = await client.get("/ingredients")
    assert response.status_code == 200
    for ingredient in response.json():
        for field in ("kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "sodium_mg"):
            value = ingredient[field]
            assert isinstance(value, int | float) and not isinstance(value, bool), (field, value)
        density = ingredient["density_g_per_ml"]
        assert density is None or isinstance(density, int | float)
        for conversion in ingredient["unit_conversions"]:
            assert isinstance(conversion["grams"], int | float)


async def test_duplicate_name_is_rejected(client: httpx.AsyncClient) -> None:
    await _create(client, GARLIC)

    response = await client.post("/ingredients", json=GARLIC)

    assert response.status_code == 409


async def test_invalid_values_are_rejected(client: httpx.AsyncClient) -> None:
    negative = {**GARLIC, "name": "ajo negativo", "kcal": -1}
    repeated_units = {
        **GARLIC,
        "name": "ajo repetido",
        "unit_conversions": [{"unit": "diente", "grams": 3}, {"unit": "Diente", "grams": 4}],
    }
    bad_source = {**GARLIC, "name": "ajo raro", "source": "wikipedia"}

    for body in (negative, repeated_units, bad_source):
        response = await client.post("/ingredients", json=body)
        assert response.status_code == 422, body


async def test_search_ignores_accents_and_case(client: httpx.AsyncClient) -> None:
    await _create(client, SALMON)
    await _create(client, GARLIC)
    await _create(client, SOY_SAUCE)

    async def names(q: str) -> list[str]:
        response = await client.get("/ingredients", params={"q": q})
        assert response.status_code == 200
        return [ingredient["name"] for ingredient in response.json()]

    assert await names("SALMON") == ["salmón"]
    assert await names("salmón") == ["salmón"]
    assert await names("atlantico") == ["salmón"]  # alias, accent and case ignored
    assert await names("MORADO") == ["ajo"]  # alias only
    assert await names("shoyu") == ["salsa de soya"]
    assert await names("sa") == ["salmón", "salsa de soya"]
    assert await names("xyz") == []


async def test_search_treats_like_wildcards_literally(client: httpx.AsyncClient) -> None:
    await _create(client, GARLIC)

    response = await client.get("/ingredients", params={"q": "%"})

    assert response.json() == []


async def test_patch_updates_fields_and_replaces_conversions(client: httpx.AsyncClient) -> None:
    created = await _create(client, GARLIC)

    response = await client.patch(
        f"/ingredients/{created['id']}",
        json={
            "kcal": 150,
            "aliases": ["ajo blanco"],
            "unit_conversions": [{"unit": "diente", "grams": 4}],
        },
    )

    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["kcal"] == 150
    assert updated["protein_g"] == 6.36  # untouched
    assert updated["aliases"] == ["ajo blanco"]
    assert updated["unit_conversions"] == [{"unit": "diente", "grams": 4}]


async def test_patch_can_clear_nullable_fields_but_not_required_ones(
    client: httpx.AsyncClient,
) -> None:
    created = await _create(client, SOY_SAUCE)

    cleared = await client.patch(f"/ingredients/{created['id']}", json={"density_g_per_ml": None})
    rejected = await client.patch(f"/ingredients/{created['id']}", json={"name": None})

    assert cleared.status_code == 200
    assert cleared.json()["density_g_per_ml"] is None
    assert rejected.status_code == 422


async def test_patch_rename_to_existing_name_conflicts(client: httpx.AsyncClient) -> None:
    await _create(client, GARLIC)
    soy = await _create(client, SOY_SAUCE)

    response = await client.patch(f"/ingredients/{soy['id']}", json={"name": "ajo"})

    assert response.status_code == 409


async def test_patch_unknown_ingredient_is_404(client: httpx.AsyncClient) -> None:
    response = await client.patch("/ingredients/999999", json={"kcal": 1})

    assert response.status_code == 404


async def test_delete_unused_ingredient(client: httpx.AsyncClient) -> None:
    created = await _create(client, SOY_SAUCE)
    response = await client.delete(f"/ingredients/{created['id']}")
    assert response.status_code == 204
    assert (await client.get("/ingredients", params={"q": "soya"})).json() == []
    assert (await client.delete(f"/ingredients/{created['id']}")).status_code == 404


async def test_delete_ingredient_in_use_is_refused_with_the_recipes(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    for slug, title in (("b-receta", "B receta"), ("a-receta", "A receta")):
        recipe = {
            "slug": slug,
            "title": title,
            "category": "comida",
            "servings": 1,
            "ingredients": [{"ingredient_id": ingredient_ids["ajo"], "quantity_g": 5}],
        }
        assert (await client.post("/recipes", json=recipe)).status_code == 201

    response = await client.delete(f"/ingredients/{ingredient_ids['ajo']}")

    assert response.status_code == 409
    body = response.json()
    assert body["recipes"] == [
        {"slug": "a-receta", "title": "A receta"},
        {"slug": "b-receta", "title": "B receta"},
    ]
    assert "2 recipe(s)" in body["detail"]
    # Still there, and the unused ones can go.
    assert (await client.get("/ingredients", params={"q": "ajo"})).json() != []
    assert (await client.delete(f"/ingredients/{ingredient_ids['salmón']}")).status_code == 204


async def test_ai_is_a_valid_source_and_list_filters_by_repeated_source(
    client: httpx.AsyncClient,
) -> None:
    await client.post("/ingredients", json=SALMON)  # usda
    await client.post("/ingredients", json={**GARLIC, "source": "ai", "source_id": None})
    await client.post("/ingredients", json={**SOY_SAUCE, "source": "manual"})

    everything = await client.get("/ingredients")
    assert len(everything.json()) == 3
    only_ai = await client.get("/ingredients", params={"source": "ai"})
    assert [i["name"] for i in only_ai.json()] == ["ajo"]
    to_review = await client.get("/ingredients", params=[("source", "ai"), ("source", "manual")])
    assert {i["name"] for i in to_review.json()} == {"ajo", "salsa de soya"}
    invalid = await client.get("/ingredients", params={"source": "other"})
    assert invalid.status_code == 422
