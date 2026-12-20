import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import health, ingest, ingredients, nutrition_sources, recipes
from app.config import Settings, get_settings
from app.db import create_engine, create_sessionmaker
from app.ingest.attempts import configure_event_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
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
            "Recipes, ingredients and computed nutrition. There is no authentication yet "
            "(planned for Phase 5): every endpoint, including writes, is open."
        ),
        lifespan=lifespan,
    )
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Content-Type"],
        )
    app.include_router(health.router)
    app.include_router(recipes.router)
    app.include_router(ingredients.router)
    app.include_router(ingest.router)
    app.include_router(nutrition_sources.router)
    return app


app = create_app()
