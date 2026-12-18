"""``python -m app.seed``: load the seed data into the database in DATABASE_URL."""

import asyncio

from app.config import get_settings
from app.db import create_engine, create_sessionmaker
from app.seed import seed


async def main() -> None:
    engine = create_engine(get_settings())
    try:
        async with create_sessionmaker(engine)() as session:
            result = await seed(session)
    finally:
        await engine.dispose()
    print(
        f"Ingredients: {result.ingredients_created} created, "
        f"{result.ingredients_updated} updated. "
        f"Recipes: {result.recipes_created} created, {result.recipes_updated} updated."
    )


if __name__ == "__main__":
    asyncio.run(main())
