"""Shared fixtures.

Integration tests run against a real Postgres: the docker compose one by default, a service
container in CI. They never touch the database named in DATABASE_URL: each session drops and
recreates ``<name>_test`` next to it and migrates it with Alembic, so the migrations are tested
too. Every test runs inside a transaction that is rolled back at the end; the API's own commits
only release savepoints.
"""

import asyncio
import os
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import URL, make_url, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool


def _database_urls() -> tuple[URL, URL]:
    raw = os.environ.get(
        "DATABASE_URL", "postgresql+asyncpg://recipes:recipes@localhost:5432/recipes"
    )
    for prefix in ("postgresql://", "postgres://"):
        if raw.startswith(prefix):
            raw = "postgresql+asyncpg://" + raw.removeprefix(prefix)
    base = make_url(raw)
    return base, base.set(database=f"{base.database}_test")


BASE_URL, TEST_URL = _database_urls()
# Point the app, the settings and Alembic at the test database before anything reads them.
os.environ["DATABASE_URL"] = TEST_URL.render_as_string(hide_password=False)

from app.config import Settings  # noqa: E402
from app.db import create_engine, get_session  # noqa: E402
from app.main import create_app  # noqa: E402

API_DIR = Path(__file__).resolve().parent.parent

ClientFactory = Callable[[FastAPI], AbstractAsyncContextManager[httpx.AsyncClient]]


async def _recreate_test_database() -> None:
    admin = create_async_engine(BASE_URL, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    name = TEST_URL.database
    async with admin.connect() as connection:
        await connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await connection.execute(text(f'CREATE DATABASE "{name}"'))
    await admin.dispose()


@pytest.fixture(scope="session")
def test_database() -> Iterator[None]:
    """A fresh, fully migrated test database. Runs outside the event loop (Alembic uses
    ``asyncio.run``)."""
    asyncio.run(_recreate_test_database())
    config = Config()
    config.set_main_option("script_location", str(API_DIR / "alembic"))
    command.upgrade(config, "head")
    yield


@pytest.fixture
def settings() -> Settings:
    return Settings()


@pytest.fixture(scope="session")
async def engine(test_database: None) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(Settings())
    yield engine
    await engine.dispose()


@pytest.fixture
async def connection(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """A connection inside a transaction that is always rolled back."""
    async with engine.connect() as connection:
        transaction = await connection.begin()
        try:
            yield connection
        finally:
            await transaction.rollback()


def _session_for(connection: AsyncConnection) -> AsyncSession:
    # commit() inside the session releases a savepoint instead of ending the outer transaction.
    return AsyncSession(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )


@pytest.fixture
async def session(connection: AsyncConnection) -> AsyncIterator[AsyncSession]:
    async with _session_for(connection) as session:
        yield session


@asynccontextmanager
async def _client_for(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    # ASGITransport does not run the lifespan, so enter it here to create the engine.
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@pytest.fixture
def client_for() -> ClientFactory:
    return _client_for


@pytest.fixture
def app(settings: Settings, connection: AsyncConnection) -> FastAPI:
    """The app, whose requests each get a session on the test's rolled-back connection."""
    app = create_app(settings)

    async def session_on_test_connection() -> AsyncIterator[AsyncSession]:
        async with _session_for(connection) as session:
            yield session

    app.dependency_overrides[get_session] = session_on_test_connection
    return app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """An API client on ``app``."""
    async with _client_for(app) as client:
        yield client


@pytest.fixture
async def ingredient_ids(client: httpx.AsyncClient) -> dict[str, int]:
    """Salmon, garlic and soy sauce (see test_ingredients_api), by name."""
    from tests.test_ingredients_api import GARLIC, SALMON, SOY_SAUCE

    ids: dict[str, int] = {}
    for body in (SALMON, GARLIC, SOY_SAUCE):
        response = await client.post("/ingredients", json=body)
        assert response.status_code == 201, response.text
        ids[body["name"]] = response.json()["id"]
    return ids
