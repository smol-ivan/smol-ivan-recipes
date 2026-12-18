"""Database engine and session helpers.

There is no module-level engine: the app's lifespan creates one and stores it on ``app.state``.
That keeps the code free of import-time side effects, so it runs the same under uvicorn, in
tests and on AWS Lambda (Mangum runs the lifespan on cold start).
"""

from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.config import Settings


def create_engine(settings: Settings) -> AsyncEngine:
    options: dict[str, Any] = {
        "pool_pre_ping": True,
        "connect_args": {"timeout": settings.db_connect_timeout},
    }
    if settings.db_use_null_pool:
        options["poolclass"] = NullPool
    else:
        options.update(
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            pool_recycle=settings.db_pool_recycle,
        )
    return create_async_engine(str(settings.database_url), **options)


def create_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]
