import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import health, ingest, ingredients, internal, nutrition_sources, publish, recipes
from app.config import Settings, get_settings
from app.db import create_engine, create_sessionmaker
from app.ingest.attempts import configure_event_logging


class InsecureConfiguration(RuntimeError):
    """The settings would expose the writes without authentication."""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    if settings.app_env == "production" and not settings.auth_enabled:
        # Without it every write would be open to anyone who reaches the API.
        raise InsecureConfiguration(
            "Refusing to start: APP_ENV is 'production' and AUTH_ENABLED is false"
        )
    logging.basicConfig(level=settings.log_level.upper())
    configure_event_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings)
        app.state.engine = engine
        app.state.sessionmaker = create_sessionmaker(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="smol-ivan-recipes API",
        version="0.1.0",
        description=(
            "Recipes, ingredients and computed nutrition. Reading published recipes is public; "
            "everything else needs a Cognito access token (Authorization: Bearer), which also "
            "shows drafts in the public reads."
        ),
        lifespan=lifespan,
    )
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type"],
        )
    app.include_router(health.router)
    app.include_router(recipes.router)
    app.include_router(ingredients.router)
    app.include_router(ingest.router)
    app.include_router(nutrition_sources.router)
    app.include_router(publish.router)
    app.include_router(internal.router)
    return app


app = create_app()
