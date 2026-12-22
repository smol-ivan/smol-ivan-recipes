"""Cognito access tokens, checked by the API itself, with test keys and the JWKS mocked."""

import time
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import jwt
import pytest
import respx
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.auth import InvalidToken, KeysUnavailable, TokenVerifier, _verifier
from app.config import Settings, get_settings
from app.db import get_session
from app.main import InsecureConfiguration, create_app
from tests.conftest import ClientFactory, _session_for
from tests.test_recipes_api import _create, _recipe

POOL_ID = "us-west-2_TestPool1"
CLIENT_ID = "test-web-client"
ISSUER = f"https://cognito-idp.us-west-2.amazonaws.com/{POOL_ID}"
JWKS_URL = f"{ISSUER}/.well-known/jwks.json"
KID = "test-key-1"


def _private_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def key() -> rsa.RSAPrivateKey:
    return _private_key()


@pytest.fixture(scope="module")
def other_key() -> rsa.RSAPrivateKey:
    return _private_key()


def _jwk(private: rsa.RSAPrivateKey, kid: str) -> dict[str, Any]:
    public: dict[str, Any] = jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
    return {**public, "kid": kid, "alg": "RS256", "use": "sig"}


def _claims(**overrides: Any) -> dict[str, Any]:
    now = int(time.time())
    claims: dict[str, Any] = {
        "sub": "0b1f7a3e-owner",
        "iss": ISSUER,
        "client_id": CLIENT_ID,
        "token_use": "access",
        "scope": "openid email profile",
        "username": "0b1f7a3e-owner",
        "iat": now,
        "exp": now + 3600,
    }
    claims.update(overrides)
    return {name: value for name, value in claims.items() if value is not None}


def _token(private: rsa.RSAPrivateKey, kid: str = KID, **overrides: Any) -> str:
    return jwt.encode(_claims(**overrides), private, algorithm="RS256", headers={"kid": kid})


def _id_token(private: rsa.RSAPrivateKey) -> str:
    # An ID token is signed by the same keys, but has aud instead of client_id.
    return _token(private, token_use="id", client_id=None, aud=CLIENT_ID, scope=None)


@pytest.fixture
def jwks(key: rsa.RSAPrivateKey) -> Iterator[respx.Route]:
    with respx.mock(assert_all_called=False) as mock:
        yield mock.get(JWKS_URL).respond(json={"keys": [_jwk(key, KID)]})


@pytest.fixture(autouse=True)
def _fresh_verifier() -> Iterator[None]:
    # The verifier (and its key cache) lives for the whole process; each test starts empty.
    _verifier.cache_clear()
    yield
    _verifier.cache_clear()


def _verifier_under_test() -> TokenVerifier:
    return TokenVerifier(ISSUER, CLIENT_ID, cache_ttl_s=3600)


# --- The verifier ---


async def test_valid_access_token(jwks: respx.Route, key: rsa.RSAPrivateKey) -> None:
    user = await _verifier_under_test().verify(_token(key))
    assert user.sub == "0b1f7a3e-owner"
    assert user.scopes == ("openid", "email", "profile")


@pytest.mark.parametrize(
    ("case", "overrides"),
    [
        ("expired", {"iat": int(time.time()) - 7200, "exp": int(time.time()) - 60}),
        ("other client", {"client_id": "someone-elses-client"}),
        ("other issuer", {"iss": "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_Other"}),
        ("no client_id", {"client_id": None}),
        ("no exp", {"exp": None}),
    ],
)
async def test_rejected_claims(
    jwks: respx.Route, key: rsa.RSAPrivateKey, case: str, overrides: dict[str, Any]
) -> None:
    with pytest.raises(InvalidToken):
        await _verifier_under_test().verify(_token(key, **overrides))


async def test_id_token_is_not_an_access_token(jwks: respx.Route, key: rsa.RSAPrivateKey) -> None:
    with pytest.raises(InvalidToken, match="access token"):
        await _verifier_under_test().verify(_id_token(key))


async def test_signature_of_another_key(jwks: respx.Route, other_key: rsa.RSAPrivateKey) -> None:
    # Same key id as the pool's key, but signed with a key the pool does not have.
    with pytest.raises(InvalidToken):
        await _verifier_under_test().verify(_token(other_key))


async def test_only_rs256(jwks: respx.Route) -> None:
    secret = "a-shared-secret-of-at-least-32-bytes"
    forged = jwt.encode(_claims(), secret, algorithm="HS256", headers={"kid": KID})
    with pytest.raises(InvalidToken, match="algorithm"):
        await _verifier_under_test().verify(forged)


@pytest.mark.parametrize("token", ["", "not-a-jwt", "a.b.c"])
async def test_malformed_token(jwks: respx.Route, token: str) -> None:
    with pytest.raises(InvalidToken):
        await _verifier_under_test().verify(token)


async def test_keys_are_cached(jwks: respx.Route, key: rsa.RSAPrivateKey) -> None:
    verifier = _verifier_under_test()
    for _ in range(3):
        await verifier.verify(_token(key))
    assert jwks.call_count == 1


async def test_rotated_key_is_fetched_once(
    jwks: respx.Route, key: rsa.RSAPrivateKey, other_key: rsa.RSAPrivateKey
) -> None:
    verifier = _verifier_under_test()
    await verifier.verify(_token(key))
    # The pool publishes a new key: a token with its kid makes the verifier fetch again.
    jwks.respond(json={"keys": [_jwk(key, KID), _jwk(other_key, "test-key-2")]})
    verifier._fetched_at = time.monotonic() - 120  # past the minimum refetch interval
    await verifier.verify(_token(other_key, kid="test-key-2"))
    assert jwks.call_count == 2


async def test_unknown_key_ids_do_not_hammer_cognito(
    jwks: respx.Route, key: rsa.RSAPrivateKey
) -> None:
    verifier = _verifier_under_test()
    await verifier.verify(_token(key))
    for n in range(5):
        with pytest.raises(InvalidToken, match="unknown key id"):
            await verifier.verify(_token(key, kid=f"made-up-{n}"))
    assert jwks.call_count == 1


async def test_jwks_unreachable(key: rsa.RSAPrivateKey) -> None:
    with respx.mock() as mock:
        mock.get(JWKS_URL).respond(503)
        with pytest.raises(KeysUnavailable):
            await _verifier_under_test().verify(_token(key))


# --- Settings and startup ---


def test_auth_needs_the_cognito_settings() -> None:
    with pytest.raises(ValidationError, match="COGNITO_USER_POOL_ID"):
        Settings(auth_enabled=True)


def test_issuer_comes_from_the_pool_id() -> None:
    settings = Settings(auth_enabled=True, cognito_user_pool_id=POOL_ID, cognito_client_id="c")
    assert settings.cognito_issuer == ISSUER


def test_production_refuses_to_start_without_auth() -> None:
    with pytest.raises(InsecureConfiguration, match="AUTH_ENABLED"):
        create_app(Settings(app_env="production", auth_enabled=False))


def test_production_starts_with_auth() -> None:
    create_app(
        Settings(
            app_env="production",
            auth_enabled=True,
            cognito_user_pool_id=POOL_ID,
            cognito_client_id=CLIENT_ID,
        )
    )


# --- Endpoints with authentication on ---


@pytest.fixture
def auth_settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "auth_enabled": True,
            "cognito_user_pool_id": POOL_ID,
            "cognito_client_id": CLIENT_ID,
            "published_only": True,
        }
    )


@pytest.fixture
async def auth_client(
    auth_settings: Settings,
    connection: AsyncConnection,
    client_for: ClientFactory,
    jwks: respx.Route,
) -> AsyncIterator[httpx.AsyncClient]:
    """Another app with authentication on, as in production, on the same rolled-back connection
    as ``client`` (which has it off and creates the test data)."""
    app = create_app(auth_settings)

    async def session_on_test_connection() -> AsyncIterator[AsyncSession]:
        async with _session_for(connection) as session:
            yield session

    app.dependency_overrides[get_session] = session_on_test_connection
    app.dependency_overrides[get_settings] = lambda: auth_settings
    async with client_for(app) as client:
        yield client


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_protected_route_without_token(auth_client: httpx.AsyncClient) -> None:
    response = await auth_client.get("/ingredients")
    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Bearer")


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("valid", 200),
        ("expired", 401),
        ("other client", 401),
        ("other issuer", 401),
        ("id token", 401),
        ("no token", 401),
        ("basic auth", 401),
    ],
)
async def test_protected_route_tokens(
    auth_client: httpx.AsyncClient, key: rsa.RSAPrivateKey, case: str, expected: int
) -> None:
    headers = {
        "valid": _bearer(_token(key)),
        "expired": _bearer(_token(key, exp=int(time.time()) - 60)),
        "other client": _bearer(_token(key, client_id="someone-elses-client")),
        "other issuer": _bearer(_token(key, iss="https://issuer.example")),
        "id token": _bearer(_id_token(key)),
        "no token": {},
        "basic auth": {"Authorization": "Basic dXNlcjpwYXNz"},
    }[case]
    response = await auth_client.get("/ingredients", headers=headers)
    assert response.status_code == expected, response.text


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/recipes"),
        ("PATCH", "/recipes/x"),
        ("DELETE", "/recipes/x"),
        ("POST", "/recipes/nutrition-preview"),
        ("POST", "/ingredients"),
        ("PATCH", "/ingredients/1"),
        ("DELETE", "/ingredients/1"),
        ("POST", "/ingest"),
        ("GET", "/ingest/attempts"),
        ("GET", "/ingest/attempts/ing_abc123"),
        ("GET", "/nutrition-sources/usda/search?q=tomato"),
        ("GET", "/nutrition-sources/usda/170457"),
        ("POST", "/admin/publish"),
        ("GET", "/admin/publish/status"),
    ],
)
async def test_every_private_route_needs_a_token(
    auth_client: httpx.AsyncClient, method: str, path: str
) -> None:
    response = await auth_client.request(method, path, json={})
    assert response.status_code == 401, response.text


async def test_public_reads_hide_drafts_without_a_token(
    client: httpx.AsyncClient,
    auth_client: httpx.AsyncClient,
    ingredient_ids: dict[str, int],
    key: rsa.RSAPrivateKey,
) -> None:
    # Created through the app without authentication (same rolled-back connection).
    await _create(client, _recipe(ingredient_ids))
    await _create(
        client, _recipe(ingredient_ids, slug="borrador", title="Borrador", status="draft")
    )
    both = {"status": ["draft", "published"]}

    anonymous = await auth_client.get("/recipes")
    assert [r["slug"] for r in anonymous.json()] == ["salmon-con-soya"]
    assert (await auth_client.get("/recipes", params=both)).status_code == 422
    assert (await auth_client.get("/recipes/borrador")).status_code == 404

    signed_in = _bearer(_token(key))
    listed = await auth_client.get("/recipes", params=both, headers=signed_in)
    assert listed.status_code == 200
    assert {r["slug"] for r in listed.json()} == {"salmon-con-soya", "borrador"}
    assert (await auth_client.get("/recipes/borrador", headers=signed_in)).status_code == 200


async def test_public_read_with_a_bad_token_is_401(
    auth_client: httpx.AsyncClient, key: rsa.RSAPrivateKey
) -> None:
    # A sent token must be valid, so the client knows to refresh it.
    expired = _bearer(_token(key, exp=int(time.time()) - 60))
    assert (await auth_client.get("/recipes", headers=expired)).status_code == 401
    assert (await auth_client.get("/health")).status_code == 200
