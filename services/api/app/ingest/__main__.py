"""``python -m app.ingest prune --days N``: delete old ingest attempts.

In production the same deletion runs every day for attempts older than 30 days: EventBridge
Scheduler invokes the Lambda (app/api/internal.py, D99). This command is for running it by hand.
"""

import argparse
import asyncio
import sys

from app.config import get_settings
from app.db import create_engine, create_sessionmaker
from app.ingest.attempts import prune_attempts


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.ingest", description="Maintenance of the AI ingestion."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    prune = commands.add_parser("prune", help="delete the ingest attempts older than N days")
    prune.add_argument("--days", type=int, required=True, help="age in days (at least 1)")
    prune.add_argument("--dry-run", action="store_true", help="only count what would be deleted")
    return parser


async def main(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    if args.days < 1:
        print("--days must be at least 1", file=sys.stderr)
        return 2
    engine = create_engine(get_settings())
    try:
        async with create_sessionmaker(engine)() as session:
            count = await prune_attempts(session, days=args.days, dry_run=args.dry_run)
    finally:
        await engine.dispose()
    verb = "Would delete" if args.dry_run else "Deleted"
    print(f"{verb} {count} ingest attempt(s) older than {args.days} day(s)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
