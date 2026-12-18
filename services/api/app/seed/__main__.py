"""``python -m app.seed``: load the seed data into the database in DATABASE_URL."""

import asyncio
import sys

from app.config import get_settings
from app.db import create_engine, create_sessionmaker
from app.seed import SeedRefusedError, seed


async def main() -> int:
    settings = get_settings()
    engine = create_engine(settings)
    try:
        async with create_sessionmaker(engine)() as session:
            result = await seed(session, app_env=settings.app_env)
    except SeedRefusedError as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        await engine.dispose()
    print(
        f"Ingredients: {result.ingredients_created} created, "
        f"{result.ingredients_updated} updated. "
        f"Recipes: {result.recipes_created} created, {result.recipes_updated} updated."
    )
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
