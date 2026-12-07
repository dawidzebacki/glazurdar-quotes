"""Scheduled jobs, run from cron or a sidecar container: `python -m glazurdar_api.jobs purge`."""

from __future__ import annotations

import argparse
import sys

from glazurdar_api.config import Settings
from glazurdar_api.db import open_db
from glazurdar_api.store import OrderStore


def purge(settings: Settings, months: int = 24) -> int:
    """Retention: erase client data of orders approved over `months` ago. No model, no graph."""
    store = OrderStore(
        settings.data_dir / "orders.db",
        settings.client_data_key,
        db=open_db(settings.database_url, settings.data_dir / "orders.db"),
    )
    try:
        return store.purge_client_data(months=months)
    finally:
        store.close()


def migrate(settings: Settings) -> str:
    """Create or update every table (idempotent). Run by deploy.sh before the new version starts."""
    from glazurdar_api.db import pg_checkpointer

    store = OrderStore(
        settings.data_dir / "orders.db",
        settings.client_data_key,
        db=open_db(settings.database_url, settings.data_dir / "orders.db"),
    )
    store.close()  # opening the store creates the order tables
    if settings.database_url:
        _, pool = pg_checkpointer(settings.database_url)  # creates the graph checkpoint tables
        pool.close()
        return "postgres"
    return "sqlite"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="glazurdar_api.jobs")
    sub = ap.add_subparsers(dest="job", required=True)
    sub.add_parser("migrate", help="create or update the tables")
    p = sub.add_parser("purge", help="erase client data 24 months after approval")
    p.add_argument("--months", type=int, default=24)
    args = ap.parse_args(argv)
    if args.job == "migrate":
        print(f"migrate: tables ready on {migrate(Settings.from_env())}")
        return 0
    n = purge(Settings.from_env(), args.months)
    print(f"purge: client data erased for {n} order(s)")  # a count, never client data
    return 0


if __name__ == "__main__":
    sys.exit(main())
