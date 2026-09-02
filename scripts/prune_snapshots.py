#!/usr/bin/env python3
"""Prune old snapshot rows to control SQLite growth."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.db import connect, db_path  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Prune old price/rating/player/ranking snapshots")
    parser.add_argument("--days", type=int, default=int(os.environ.get("SNAPSHOT_RETAIN_DAYS", "90")))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    conn = connect()
    cutoff = f"-{max(7, args.days)} days"
    tables = [
        ("price_snapshots", "captured_at"),
        ("ratings", "captured_at"),
        ("player_stats", "captured_at"),
        ("rankings", "captured_at"),
    ]
    total = 0
    for table, col in tables:
        count_row = conn.execute(
            f"SELECT COUNT(*) AS c FROM {table} WHERE {col} < datetime('now', ?)",
            (cutoff,),
        ).fetchone()
        n = int(count_row["c"])
        total += n
        if args.dry_run:
            print(f"[dry-run] would delete {n} rows from {table}")
            continue
        conn.execute(f"DELETE FROM {table} WHERE {col} < datetime('now', ?)", (cutoff,))
        print(f"deleted {n} rows from {table}")

    if not args.dry_run:
        conn.commit()
        conn.execute("VACUUM")
        conn.commit()
    conn.close()
    print(f"done ({'dry-run' if args.dry_run else 'committed'}), db={db_path()}, rows={total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
