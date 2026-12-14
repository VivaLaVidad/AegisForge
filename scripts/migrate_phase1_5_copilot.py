"""Repeatable Phase 1.5 schema migration script for Copilot persistence tables.

Adds the nullable `request_hash VARCHAR(64)` column to `copilot_task_runs` so task-level
idempotency checks can deterministically detect same-key / different-payload conflicts
without relying on redacted `input_summary_json`.

NOTE: `Base.metadata.create_all` is ONLY for initializing blank ephemeral test databases and
is NOT a production migration mechanism. Always run this explicit script (with `--dry-run`
first) against an explicit `--db-url`.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path
from typing import Any


def _extract_sqlite_path(db_url: str) -> Path | None:
    if db_url.startswith("sqlite+aiosqlite:///"):
        return Path(db_url.removeprefix("sqlite+aiosqlite:///"))
    if db_url.startswith("sqlite:///"):
        return Path(db_url.removeprefix("sqlite:///"))
    if "://" not in db_url:
        return Path(db_url)
    return None


def migrate_sqlite(db_path: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Idempotently add `request_hash VARCHAR(64)` to `copilot_task_runs` in SQLite."""
    if not db_path.exists():
        return {
            "dialect": "sqlite",
            "db_path": str(db_path),
            "status": "SKIPPED_DB_NOT_FOUND",
            "applied": False,
        }

    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        table_exists = cur.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='copilot_task_runs'"
        ).fetchone()
        if not table_exists:
            return {
                "dialect": "sqlite",
                "db_path": str(db_path),
                "status": "SKIPPED_TABLE_NOT_PRESENT",
                "applied": False,
            }

        cols = [row[1] for row in cur.execute("PRAGMA table_info(copilot_task_runs)").fetchall()]
        if "request_hash" in cols:
            return {
                "dialect": "sqlite",
                "db_path": str(db_path),
                "status": "ALREADY_MIGRATED",
                "applied": False,
                "columns": cols,
            }

        sql = "ALTER TABLE copilot_task_runs ADD COLUMN request_hash VARCHAR(64)"
        if dry_run:
            return {
                "dialect": "sqlite",
                "db_path": str(db_path),
                "status": "DRY_RUN_PENDING",
                "applied": False,
                "sql": sql,
            }

        cur.execute(sql)
        conn.commit()
        new_cols = [row[1] for row in cur.execute("PRAGMA table_info(copilot_task_runs)").fetchall()]
        return {
            "dialect": "sqlite",
            "db_path": str(db_path),
            "status": "MIGRATED",
            "applied": True,
            "sql": sql,
            "columns": new_cols,
        }
    finally:
        conn.close()


def postgresql_migration_sql() -> str:
    """Return idempotent PostgreSQL DDL for future production multi-worker migration."""
    return "ALTER TABLE copilot_task_runs ADD COLUMN IF NOT EXISTS request_hash VARCHAR(64);"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 1.5 Copilot DB migration (copilot_task_runs.request_hash)")
    parser.add_argument("--db-url", required=True, help="Explicit target SQLite URL/path (never implicit).")
    parser.add_argument("--dry-run", action="store_true", help="Inspect schema and print planned DDL without writing.")
    args = parser.parse_args(argv)

    if args.db_url.startswith("postgresql"):
        print(f"[postgresql] planned DDL: {postgresql_migration_sql()}")
        if args.dry_run:
            return 0
        print("[postgresql] direct execution requires Alembic/psycopg in production environment.", file=sys.stderr)
        return 2

    sqlite_path = _extract_sqlite_path(args.db_url)
    if sqlite_path is None:
        print(f"Unsupported database URL: {args.db_url}", file=sys.stderr)
        return 2

    result = migrate_sqlite(sqlite_path, dry_run=args.dry_run)
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
