"""Cognito access tokens.

API Gateway's JWT authorizer guards the protected routes, but the API checks every token again
(defense in depth) and is the only check on the public reads, which have no authorizer: there a
valid token shows drafts too (D79). A token is valid when:

- it is signed (RS256) by a key of the user pool's JWKS, fetched over HTTPS and kept in memory;
- it has not expired, and its ``iss`` is the user pool;
- ``token_use`` is ``access`` (API Gateway would also accept an ID token) and ``client_id`` is
  the web client.

With ``AUTH_ENABLED=false`` (local development) nothing is checked.
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any

import httpx
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

# A token whose key id is not in the cached JWKS triggers a new fetch (the pool rotated its
# keys), but no more often than this: a stream of made-up key ids must not hammer Cognito.
_MIN_REFETCH_INTERVAL_S = 60
_JWKS_TIMEOUT_S = 5

UNAUTHORIZED: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"description": "Missing, expired or invalid access token."}
}


class InvalidToken(Exception):
    """The token is not a valid access token of this user pool and client."""


class KeysUnavailable(Exception):
    """The user pool's signing keys could not be fetched."""


@dataclass(frozen=True)
class User:
    sub: str
    username: str | None
    scopes: tuple[str, ...]


class TokenVerifier:
    """Verifies Cognito access tokens against the user pool's JWKS, cached in memory."""

    def __init__(self, issuer: str, client_id: str, *, cache_ttl_s: float) -> None:
        self.issuer = issuer
        self.client_id = client_id
        self.jwks_url = f"{issuer}/.well-known/jwks.json"
        self._cache_ttl_s = cache_ttl_s
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at: float | None = None
        self._lock = asyncio.Lock()

    async def verify(self, token: str) -> User:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as error:
            raise InvalidToken("malformed token") from error
        if header.get("alg") != "RS256":
            raise InvalidToken("unexpected signing algorithm")
        kid = header.get("kid")
        if not isinstance(kid, str):
            raise InvalidToken("no key id")

        key = await self._key(kid)
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                key=key.key,
                algorithms=["RS256"],
                issuer=self.issuer,
                # Access tokens carry client_id instead of aud.
                options={
                    "require": ["exp", "iat", "iss", "sub", "token_use", "client_id"],
                    "verify_aud": False,
                },
            )
        except jwt.PyJWTError as error:
            raise InvalidToken(str(error)) from error
        if claims["token_use"] != "access":
            raise InvalidToken("not an access token")
        if claims["client_id"] != self.client_id:
            raise InvalidToken("token of another client")
        scope = claims.get("scope")
        return User(
            sub=str(claims["sub"]),
            username=claims.get("username"),
            scopes=tuple(scope.split()) if isinstance(scope, str) else (),
        )

    async def _key(self, kid: str) -> jwt.PyJWK:
        now = time.monotonic()
        fresh = self._fetched_at is not None and now - self._fetched_at < self._cache_ttl_s
        if fresh and kid in self._keys:
            return self._keys[kid]
        async with self._lock:
            # Another request may have refreshed the keys while this one waited.
            now = time.monotonic()
            age = None if self._fetched_at is None else now - self._fetched_at
            stale = age is None or age >= self._cache_ttl_s
            unknown_kid = kid not in self._keys and (age is None or age >= _MIN_REFETCH_INTERVAL_S)
            if stale or unknown_kid:
                await self._fetch()
        try:
            return self._keys[kid]
        except KeyError:
            raise InvalidToken("unknown key id") from None

    async def _fetch(self) -> None:
        try:
            async with httpx.AsyncClient(timeout=_JWKS_TIMEOUT_S) as client:
                response = await client.get(self.jwks_url)
                response.raise_for_status()
                key_set = jwt.PyJWKSet.from_dict(response.json())
        except (httpx.HTTPError, ValueError, jwt.PyJWTError) as error:
            logger.exception("Could not fetch the user pool's JWKS")
            # Keep serving the keys we have; only fail when there are none.
            if not self._keys:
                raise KeysUnavailable from error
            return
        self._keys = {key.key_id: key for key in key_set.keys if key.key_id}
        self._fetched_at = time.monotonic()


@lru_cache
def _verifier(issuer: str, client_id: str, cache_ttl_s: float) -> TokenVerifier:
    # One per process (Lambda execution environment), so the keys stay cached between requests.
    return TokenVerifier(issuer, client_id, cache_ttl_s=cache_ttl_s)


def token_verifier(settings: Settings) -> TokenVerifier:
    assert settings.cognito_issuer and settings.cognito_client_id  # checked by Settings
    return _verifier(settings.cognito_issuer, settings.cognito_client_id, settings.jwks_cache_ttl_s)


# Declares the scheme in the OpenAPI document; the header itself is read below, so that a header
# with another scheme ("Basic ...") is rejected instead of being taken for no token at all.
_bearer = HTTPBearer(
    auto_error=False,
    description="Cognito access token (Authorization Code + PKCE sign-in of the web client).",
)


def _unauthorized(message: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        detail=message,
        headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
    )


async def optional_user(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User | None:
    """The signed-in user, or None without a token. A token that is sent must be valid: 401
    otherwise, so the client knows to refresh it instead of silently getting less. Always None
    when authentication is off."""
    if not settings.auth_enabled:
        return None
    header = request.headers.get("Authorization")
    if header is None:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _unauthorized("Expected a Bearer token")
    verifier = token_verifier(settings)
    try:
        return await verifier.verify(token.strip())
    except InvalidToken as error:
        logger.info("Rejected token: %s", error)
        raise _unauthorized("Invalid or expired token") from error
    except KeysUnavailable as error:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, detail="Cannot verify tokens right now"
        ) from error


async def require_user(
    settings: Annotated[Settings, Depends(get_settings)],
    user: Annotated[User | None, Depends(optional_user)],
) -> User | None:
    """A valid access token is required (401 otherwise). None only when authentication is off."""
    if settings.auth_enabled and user is None:
        raise _unauthorized("Sign in to use this endpoint")
    return user


OptionalUser = Annotated[User | None, Depends(optional_user)]
