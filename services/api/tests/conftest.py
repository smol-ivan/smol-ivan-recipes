import os
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import httpx
import pytest
from fastapi import FastAPI

# Tests run against a real Postgres: the docker compose one by default, a service container in CI.
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://recipes:recipes@localhost:5432/recipes")

from app.config import Settings
from app.main import create_app

ClientFactory = Callable[[FastAPI], AbstractAsyncContextManager[httpx.AsyncClient]]


@asynccontextmanager
async def _client_for(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    # ASGITransport does not run the lifespan, so enter it here to create the engine.
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@pytest.fixture
def settings() -> Settings:
    return Settings()


@pytest.fixture
def client_for() -> ClientFactory:
    return _client_for


@pytest.fixture
async def client(settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    async with _client_for(create_app(settings)) as client:
        yield client
