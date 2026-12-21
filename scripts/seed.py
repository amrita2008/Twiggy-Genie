"""Seed restaurants and dishes from the dataset into PostgreSQL."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402
from app.db.session import Database  # noqa: E402
from app.services.seed import seed_dataset  # noqa: E402


async def run_seed(data_dir: Path) -> int:
    settings = get_settings()
    database = Database(settings.sqlalchemy_database_url)
    try:
        async with database.session_factory() as session:
            report = await seed_dataset(session, data_dir)
    finally:
        await database.dispose()
    print(json.dumps(report.to_dict(), sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load the Twiggy Genie restaurant dataset.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="Directory containing restaurants.json and dishes.json",
    )
    args = parser.parse_args(argv)
    return asyncio.run(run_seed(args.data_dir))


if __name__ == "__main__":
    raise SystemExit(main())
