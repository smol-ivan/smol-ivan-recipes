"""CORS is off unless CORS_ORIGINS lists the browser origins allowed to call the API."""

import pytest

from app.config import Settings
from app.main import create_app
from tests.conftest import ClientFactory

ORIGIN = "http://localhost:4321"


def _preflight(origin: str) -> dict[str, str]:
    return {
        "Origin": origin,
        "Access-Control-Request-Method": "PATCH",
        "Access-Control-Request-Headers": "content-type",
    }


async def test_allowed_origin(settings: Settings, client_for: ClientFactory) -> None:
    app = create_app(settings.model_copy(update={"cors_origins": [ORIGIN]}))
    async with client_for(app) as client:
        preflight = await client.options("/recipes/x", headers=_preflight(ORIGIN))
        simple = await client.get("/health", headers={"Origin": ORIGIN})

    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == ORIGIN
    assert "PATCH" in preflight.headers["access-control-allow-methods"]
    assert simple.headers["access-control-allow-origin"] == ORIGIN


async def test_other_origin_is_not_allowed(settings: Settings, client_for: ClientFactory) -> None:
    app = create_app(settings.model_copy(update={"cors_origins": [ORIGIN]}))
    async with client_for(app) as client:
        preflight = await client.options("/recipes/x", headers=_preflight("http://evil.test"))
        simple = await client.get("/health", headers={"Origin": "http://evil.test"})

    assert preflight.status_code == 400
    assert "access-control-allow-origin" not in simple.headers


async def test_no_cors_headers_by_default(settings: Settings, client_for: ClientFactory) -> None:
    app = create_app(settings.model_copy(update={"cors_origins": []}))
    async with client_for(app) as client:
        response = await client.get("/health", headers={"Origin": ORIGIN})

    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", []),
        (ORIGIN, [ORIGIN]),
        (" http://localhost:4321/ , https://recetas.example ", [ORIGIN, "https://recetas.example"]),
    ],
)
def test_origins_come_comma_separated_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, raw: str, expected: list[str]
) -> None:
    monkeypatch.setenv("CORS_ORIGINS", raw)

    assert Settings().cors_origins == expected
