"""Integration tests for /recipes against a real Postgres."""

from typing import Any

import httpx
from fastapi import FastAPI

from app.config import Settings, get_settings


def _recipe(ids: dict[str, int], **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "slug": "salmon-con-soya",
        "title": "Salmón con soya",
        "description": "Salmón sellado con salsa de soya y ajo.",
        "category": "comida",
        "role": "protein",
        "servings": 2,
        "prep_min": 10,
        "cook_min": 15,
        "fridge_days": 3,
        "status": "published",
        "tags": ["Pescado", "CenaRápida"],
        "ingredients": [
            {
                "ingredient_id": ids["salmón"],
                "quantity_g": 400,
                "display_quantity": 2,
                "display_unit": "filete",
                "group_name": "Base",
            },
            {
                "ingredient_id": ids["salsa de soya"],
                "quantity_g": 48.69,
                "display_quantity": 45,
                "display_unit": "ml",
                "group_name": "Glaseado",
            },
            {
                "ingredient_id": ids["ajo"],
                "quantity_g": 3,
                "display_quantity": 1,
                "display_unit": "diente",
                "note": "prensado",
                "group_name": "Glaseado",
                "optional": True,
            },
        ],
        "steps": [
            {"instruction": "Seca el salmón.", "stage_label": "SECADO"},
            {
                "instruction": "Séllalo con la piel hacia abajo.",
                "stage_label": "SELLADO",
                "condition_label": "Fuego medio-alto · 4 min",
            },
        ],
        "notes": [{"type": "substitution", "related_to": "Soya", "content": "Usa tamari."}],
    }
    body.update(overrides)
    return body


async def _create(client: httpx.AsyncClient, body: dict[str, Any]) -> dict[str, Any]:
    response = await client.post("/recipes", json=body)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


async def test_create_and_get_recipe_with_nutrition(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _create(client, _recipe(ingredient_ids))

    response = await client.get("/recipes/salmon-con-soya")

    assert response.status_code == 200
    recipe = response.json()
    assert recipe["title"] == "Salmón con soya"
    assert recipe["tags"] == ["CenaRápida", "Pescado"]
    assert [line["ingredient_name"] for line in recipe["ingredients"]] == [
        "salmón",
        "salsa de soya",
        "ajo",
    ]
    assert [line["position"] for line in recipe["ingredients"]] == [0, 1, 2]
    assert recipe["ingredients"][2]["optional"] is True
    assert recipe["steps"][1]["condition_label"] == "Fuego medio-alto · 4 min"
    assert recipe["notes"][0]["content"] == "Usa tamari."

    # Salmon 400 g + soy sauce 48.69 g; the garlic is optional and does not count.
    # kcal: 208 * 4 + 53 * 0.4869 = 832 + 25.8057 = 857.8 -> 858; per serving 428.9 -> 429
    # protein: 20.42 * 4 + 8.14 * 0.4869 = 81.68 + 3.963 = 85.643 -> 85.6; per serving 42.8
    # sodium: 59 * 4 + 5493 * 0.4869 = 236 + 2674.54 = 2910.54 -> 2911; per serving 1455
    assert recipe["nutrition"]["total"]["kcal"] == 858
    assert recipe["nutrition"]["total"]["protein_g"] == 85.6
    assert recipe["nutrition"]["total"]["sodium_mg"] == 2911
    assert recipe["nutrition"]["per_serving"]["kcal"] == 429
    assert recipe["nutrition"]["per_serving"]["protein_g"] == 42.8
    assert recipe["nutrition"]["per_serving"]["sodium_mg"] == 1455


async def test_numeric_fields_are_json_numbers(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _create(client, _recipe(ingredient_ids))

    recipe = (await client.get("/recipes/salmon-con-soya")).json()

    def is_number(value: object) -> bool:
        return isinstance(value, int | float) and not isinstance(value, bool)

    for scope in ("total", "per_serving"):
        for field, value in recipe["nutrition"][scope].items():
            assert is_number(value), (scope, field, value)
    for line in recipe["ingredients"]:
        assert is_number(line["quantity_g"]), line
        assert is_number(line["display_quantity"]), line


async def test_discarded_ingredients_are_listed_but_add_no_nutrition(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    body = _recipe(
        ingredient_ids,
        ingredients=[
            {"ingredient_id": ingredient_ids["salmón"], "quantity_g": 400},
            {
                "ingredient_id": ingredient_ids["salsa de soya"],
                "quantity_g": 100,
                "discarded": True,
            },
        ],
    )
    created = await _create(client, body)

    assert [line["discarded"] for line in created["ingredients"]] == [False, True]
    assert created["nutrition"]["total"]["kcal"] == 832  # salmon only: 208 * 4
    assert created["nutrition"]["total"]["sodium_mg"] == 236

    patched = await client.patch(
        "/recipes/salmon-con-soya",
        json={
            "ingredients": [
                {"ingredient_id": ingredient_ids["salmón"], "quantity_g": 400},
                {"ingredient_id": ingredient_ids["salsa de soya"], "quantity_g": 100},
            ]
        },
    )

    assert patched.status_code == 200, patched.text
    assert patched.json()["ingredients"][1]["discarded"] is False
    assert patched.json()["nutrition"]["total"]["kcal"] == 885  # 832 + 53


async def test_duplicate_slug_conflicts(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _create(client, _recipe(ingredient_ids))

    response = await client.post("/recipes", json=_recipe(ingredient_ids))

    assert response.status_code == 409


async def test_unknown_ingredient_is_rejected(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    body = _recipe(ingredient_ids, ingredients=[{"ingredient_id": 999999, "quantity_g": 10}])

    response = await client.post("/recipes", json=body)

    assert response.status_code == 422
    assert "999999" in response.json()["detail"]


async def test_invalid_recipe_values_are_rejected(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    for overrides in (
        {"slug": "Not A Slug"},
        {"category": "pescado"},
        {"servings": 0},
        {"role": "dessert"},
    ):
        response = await client.post("/recipes", json=_recipe(ingredient_ids, **overrides))
        assert response.status_code == 422, overrides


async def test_list_filters(client: httpx.AsyncClient, ingredient_ids: dict[str, int]) -> None:
    await _create(client, _recipe(ingredient_ids))
    await _create(
        client,
        _recipe(
            ingredient_ids,
            slug="caldo-de-ajo",
            title="Caldo de ajo",
            category="basicos",
            role="base",
            tags=["Vegano"],
        ),
    )
    await _create(
        client, _recipe(ingredient_ids, slug="borrador", title="Borrador", status="draft")
    )

    async def slugs(**params: str | list[str]) -> list[str]:
        response = await client.get("/recipes", params=params)
        assert response.status_code == 200, response.text
        return sorted(recipe["slug"] for recipe in response.json())

    assert await slugs() == ["caldo-de-ajo", "salmon-con-soya"]  # drafts hidden by default
    assert await slugs(status="draft") == ["borrador"]
    # Repeat status to list several at once, as the admin list does.
    assert await slugs(status=["draft", "published"]) == [
        "borrador",
        "caldo-de-ajo",
        "salmon-con-soya",
    ]
    assert await slugs(status=["draft", "published"], category="basicos") == ["caldo-de-ajo"]
    assert await slugs(category="basicos") == ["caldo-de-ajo"]
    assert await slugs(role="protein") == ["salmon-con-soya"]
    assert await slugs(tag="pescado") == ["salmon-con-soya"]  # tag ignores case
    assert await slugs(tag="vegano", category="comida") == []


async def test_list_rejects_unknown_status(client: httpx.AsyncClient) -> None:
    response = await client.get("/recipes", params={"status": ["draft", "archived"]})

    assert response.status_code == 422


async def test_ids_are_stable_and_in_list_and_detail(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    first = await _create(client, _recipe(ingredient_ids, slug="primera"))
    second = await _create(client, _recipe(ingredient_ids, slug="segunda"))
    assert (await client.delete("/recipes/primera")).status_code == 204
    third = await _create(client, _recipe(ingredient_ids, slug="tercera"))

    # Ids are never reused, so codes built from them do not shift when a recipe is deleted.
    assert first["id"] < second["id"] < third["id"]
    listed = {r["slug"]: r["id"] for r in (await client.get("/recipes")).json()}
    assert listed == {"segunda": second["id"], "tercera": third["id"]}
    patched = await client.patch("/recipes/segunda", json={"slug": "segunda-v2"})
    assert patched.json()["id"] == second["id"]


async def test_list_has_no_nutrition(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _create(client, _recipe(ingredient_ids))

    [summary] = (await client.get("/recipes")).json()

    assert summary["tags"] == ["CenaRápida", "Pescado"]
    assert "nutrition" not in summary
    assert "ingredients" not in summary


async def test_tags_are_shared_ignoring_case(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _create(client, _recipe(ingredient_ids))
    second = await _create(client, _recipe(ingredient_ids, slug="otro", tags=["PESCADO"]))

    # The existing spelling wins.
    assert second["tags"] == ["Pescado"]


async def test_patch_scalars_and_replace_lists(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    created = await _create(client, _recipe(ingredient_ids))

    response = await client.patch(
        "/recipes/salmon-con-soya",
        json={
            "title": "Salmón glaseado",
            "servings": 4,
            "role": None,
            "tags": ["Rápido"],
            "ingredients": [
                {"ingredient_id": ingredient_ids["salmón"], "quantity_g": 200},
                {"ingredient_id": ingredient_ids["ajo"], "quantity_g": 6},
            ],
            "steps": [{"instruction": "Cocina todo."}],
        },
    )

    assert response.status_code == 200, response.text
    recipe = response.json()
    assert recipe["title"] == "Salmón glaseado"
    assert recipe["role"] is None
    assert recipe["tags"] == ["Rápido"]
    assert [line["ingredient_name"] for line in recipe["ingredients"]] == ["salmón", "ajo"]
    assert [step["instruction"] for step in recipe["steps"]] == ["Cocina todo."]
    assert recipe["notes"] == created["notes"]  # not sent, so untouched
    assert recipe["prep_min"] == 10  # not sent, so untouched
    assert recipe["updated_at"] >= created["updated_at"]
    # 208 * 2 + 149 * 0.06 = 416 + 8.94 = 424.94 -> 425; 4 servings -> 106.2 -> 106
    assert recipe["nutrition"]["total"]["kcal"] == 425
    assert recipe["nutrition"]["per_serving"]["kcal"] == 106


async def test_patch_keeps_positions_when_reordering(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    created = await _create(client, _recipe(ingredient_ids))
    reversed_steps = [{"instruction": step["instruction"]} for step in reversed(created["steps"])]

    response = await client.patch("/recipes/salmon-con-soya", json={"steps": reversed_steps})

    assert response.status_code == 200, response.text
    assert [step["instruction"] for step in response.json()["steps"]] == [
        "Séllalo con la piel hacia abajo.",
        "Seca el salmón.",
    ]


async def test_patch_slug(client: httpx.AsyncClient, ingredient_ids: dict[str, int]) -> None:
    await _create(client, _recipe(ingredient_ids))
    await _create(client, _recipe(ingredient_ids, slug="otra"))

    conflict = await client.patch("/recipes/salmon-con-soya", json={"slug": "otra"})
    renamed = await client.patch("/recipes/salmon-con-soya", json={"slug": "salmon-nuevo"})

    assert conflict.status_code == 409
    assert renamed.status_code == 200
    assert (await client.get("/recipes/salmon-nuevo")).status_code == 200
    assert (await client.get("/recipes/salmon-con-soya")).status_code == 404


async def test_patch_rejects_null_for_required_fields(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _create(client, _recipe(ingredient_ids))

    response = await client.patch("/recipes/salmon-con-soya", json={"title": None})

    assert response.status_code == 422


async def test_delete_recipe(client: httpx.AsyncClient, ingredient_ids: dict[str, int]) -> None:
    await _create(client, _recipe(ingredient_ids))

    deleted = await client.delete("/recipes/salmon-con-soya")
    again = await client.delete("/recipes/salmon-con-soya")

    assert deleted.status_code == 204
    assert again.status_code == 404
    assert (await client.get("/recipes/salmon-con-soya")).status_code == 404
    # Ingredients are not deleted with the recipe.
    assert len((await client.get("/ingredients")).json()) == 3


async def test_missing_recipe_is_404(client: httpx.AsyncClient) -> None:
    assert (await client.get("/recipes/no-existe")).status_code == 404
    assert (await client.patch("/recipes/no-existe", json={"title": "x"})).status_code == 404


async def test_openapi_documents_the_endpoints(client: httpx.AsyncClient) -> None:
    schema = (await client.get("/openapi.json")).json()

    paths = schema["paths"]
    assert set(paths["/recipes"]) == {"get", "post"}
    assert set(paths["/recipes/{slug}"]) == {"get", "patch", "delete"}
    assert set(paths["/recipes/nutrition-preview"]) == {"post"}
    assert set(paths["/ingredients"]) == {"get", "post"}
    assert set(paths["/ingredients/{ingredient_id}"]) == {"patch", "delete"}
    assert set(paths["/ingest"]) == {"post"}
    nutrition = schema["components"]["schemas"]["NutritionValues"]["properties"]
    assert nutrition["kcal"]["type"] == "number"


async def test_published_only_hides_drafts(
    app: FastAPI, client: httpx.AsyncClient, ingredient_ids: dict[str, int], settings: Settings
) -> None:
    await _create(client, _recipe(ingredient_ids))
    await _create(
        client, _recipe(ingredient_ids, slug="borrador", title="Borrador", status="draft")
    )
    app.dependency_overrides[get_settings] = lambda: settings.model_copy(
        update={"published_only": True}
    )

    listed = await client.get("/recipes")
    assert [r["slug"] for r in listed.json()] == ["salmon-con-soya"]
    # Asking for published explicitly is fine; asking for anything else is refused.
    assert (await client.get("/recipes", params={"status": "published"})).status_code == 200
    for status in ("draft", "archived"):
        refused = await client.get("/recipes", params={"status": ["published", status]})
        assert refused.status_code == 422, status
    assert (await client.get("/recipes/salmon-con-soya")).status_code == 200
    assert (await client.get("/recipes/borrador")).status_code == 404


async def test_drafts_are_visible_by_default(
    client: httpx.AsyncClient, ingredient_ids: dict[str, int]
) -> None:
    await _create(
        client, _recipe(ingredient_ids, slug="borrador", title="Borrador", status="draft")
    )
    assert (await client.get("/recipes/borrador")).status_code == 200
    assert (await client.get("/recipes", params={"status": "draft"})).status_code == 200
