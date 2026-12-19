"""``python -m app.backup export FILE`` and ``python -m app.backup import FILE``."""

import argparse
import asyncio
import sys
from pathlib import Path

from pydantic import ValidationError

from app.backup import Backup, BackupError, export_backup, import_backup
from app.config import get_settings
from app.db import create_engine, create_sessionmaker


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.backup", description="Back up recipes and ingredients as JSON."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="write every recipe and ingredient to FILE")
    export.add_argument("file", type=Path)
    restore = commands.add_parser("import", help="upsert the recipes and ingredients in FILE")
    restore.add_argument("file", type=Path)
    restore.add_argument(
        "--allow-production",
        action="store_true",
        help="run even when APP_ENV is 'production' (overwrites data)",
    )
    return parser


async def main(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    engine = create_engine(settings)
    try:
        async with create_sessionmaker(engine)() as session:
            if args.command == "export":
                backup = await export_backup(session)
                args.file.write_text(backup.model_dump_json(indent=2) + "\n", encoding="utf-8")
                print(
                    f"Exported {len(backup.ingredients)} ingredients and "
                    f"{len(backup.recipes)} recipes to {args.file}"
                )
                return 0

            # The guard comes first, so a production run does not even read the file.
            if settings.app_env.strip().lower() == "production" and not args.allow_production:
                print(
                    "Refusing to import: APP_ENV is 'production'. An import overwrites recipes "
                    "and ingredients; pass --allow-production if that is what you want.",
                    file=sys.stderr,
                )
                return 1
            try:
                backup = Backup.model_validate_json(args.file.read_text(encoding="utf-8"))
            except (OSError, ValidationError) as error:
                print(f"Cannot read the backup {args.file}: {error}", file=sys.stderr)
                return 1
            result = await import_backup(
                session,
                backup,
                app_env=settings.app_env,
                allow_production=args.allow_production,
            )
            print(
                f"Ingredients: {result.ingredients_created} created, "
                f"{result.ingredients_updated} updated. "
                f"Recipes: {result.recipes_created} created, {result.recipes_updated} updated."
            )
            return 0
    except BackupError as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
