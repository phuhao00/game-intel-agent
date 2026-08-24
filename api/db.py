"""SQLite helpers shared by the dashboard API."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from api.platforms import PLATFORM_SQL_CHECK, PLATFORMS

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "game_intel.db"
SCHEMA_PATH = ROOT / "db" / "schema.sql"


def db_path() -> Path:
    """Shared SQLite path for API + Scrapy pipeline (absolute)."""
    raw = os.environ.get("GAME_INTEL_DB", str(DEFAULT_DB))
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    return path.resolve()


def connect(path: Path | None = None) -> sqlite3.Connection:
    target = path or db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    # timeout helps parallel scrapy writers (WAL + busy wait)
    conn = sqlite3.connect(str(target), check_same_thread=False, timeout=60.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")
    return conn


def migrate_games_platform_check(conn: sqlite3.Connection) -> None:
    """Rebuild games table when platform CHECK whitelist is outdated.

    SQLite cannot ALTER CHECK constraints; CREATE TABLE IF NOT EXISTS
    will not update an existing table.
    """
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='games'"
    ).fetchone()
    if not row or not row[0]:
        return
    sql = row[0]
    # Already includes latest platforms
    if all(f"'{p}'" in sql for p in PLATFORMS):
        return

    conn.execute("PRAGMA foreign_keys = OFF")
    conn.executescript(
        f"""
        CREATE TABLE IF NOT EXISTS games_new (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            title           TEXT NOT NULL,
            platform        TEXT NOT NULL CHECK (platform IN {PLATFORM_SQL_CHECK}),
            platform_id     TEXT NOT NULL,
            slug            TEXT,
            developer       TEXT,
            publisher       TEXT,
            release_date    TEXT,
            description     TEXT,
            cover_url       TEXT,
            store_url       TEXT,
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at      TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (platform, platform_id)
        );
        INSERT OR IGNORE INTO games_new
            (id, title, platform, platform_id, slug, developer, publisher,
             release_date, description, cover_url, store_url, created_at, updated_at)
        SELECT id, title, platform, platform_id, slug, developer, publisher,
               release_date, description, cover_url, store_url, created_at, updated_at
        FROM games
        WHERE platform IN {PLATFORM_SQL_CHECK};
        DROP TABLE games;
        ALTER TABLE games_new RENAME TO games;
        """
    )
    conn.execute("PRAGMA foreign_keys = ON")
    conn.commit()


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    migrate_games_platform_check(conn)
    conn.commit()


def is_empty(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT COUNT(*) AS c FROM games").fetchone()
    return int(row["c"]) == 0
