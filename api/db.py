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


def migrate_indexes(conn: sqlite3.Connection) -> None:
    """Ensure performance indexes exist on older databases."""
    conn.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_games_platform ON games (platform);
        CREATE INDEX IF NOT EXISTS idx_games_title ON games (title COLLATE NOCASE);
        CREATE INDEX IF NOT EXISTS idx_tags_tag ON tags (tag, tag_type);
        CREATE INDEX IF NOT EXISTS idx_games_updated ON games (updated_at DESC);
        CREATE INDEX IF NOT EXISTS idx_games_created ON games (created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_player_game_time ON player_stats (game_id, captured_at DESC);
        CREATE INDEX IF NOT EXISTS idx_price_captured ON price_snapshots (captured_at DESC);
        CREATE INDEX IF NOT EXISTS idx_news_captured ON news_items (captured_at DESC);
        CREATE INDEX IF NOT EXISTS idx_ratings_captured ON ratings (captured_at DESC);
        """
    )


def migrate_industry_enrich_status_check(conn: sqlite3.Connection) -> None:
    """Rebuild enriched table when status CHECK omits 'skipped'."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='industry_intel_enriched'"
    ).fetchone()
    if not row or not row[0]:
        return
    if "'skipped'" in row[0]:
        return

    conn.execute("PRAGMA foreign_keys = OFF")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS industry_intel_enriched_new (
            news_id         INTEGER PRIMARY KEY REFERENCES news_items(id) ON DELETE CASCADE,
            title_zh        TEXT,
            summary_zh      TEXT,
            analysis_zh     TEXT,
            tags_json       TEXT,
            entities_json   TEXT,
            status          TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'done', 'failed', 'skipped')),
            enriched_at     TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO industry_intel_enriched_new
            (news_id, title_zh, summary_zh, analysis_zh, tags_json, entities_json,
             status, enriched_at)
        SELECT news_id, title_zh, summary_zh, analysis_zh, tags_json, entities_json,
               status, enriched_at
        FROM industry_intel_enriched;
        DROP TABLE industry_intel_enriched;
        ALTER TABLE industry_intel_enriched_new RENAME TO industry_intel_enriched;
        CREATE INDEX IF NOT EXISTS idx_industry_enriched_status
            ON industry_intel_enriched (status, enriched_at DESC);
        """
    )
    conn.execute("PRAGMA foreign_keys = ON")


def migrate_industry_enrich(conn: sqlite3.Connection) -> None:
    """Ensure industry enrichment tables exist on older databases."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS industry_intel_enriched (
            news_id         INTEGER PRIMARY KEY REFERENCES news_items(id) ON DELETE CASCADE,
            title_zh        TEXT,
            summary_zh      TEXT,
            analysis_zh     TEXT,
            tags_json       TEXT,
            entities_json   TEXT,
            status          TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'done', 'failed', 'skipped')),
            enriched_at     TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_industry_enriched_status
            ON industry_intel_enriched (status, enriched_at DESC);

        CREATE TABLE IF NOT EXISTS industry_daily_digest (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            digest_date     TEXT NOT NULL,
            category        TEXT NOT NULL,
            summary_zh      TEXT,
            highlights_json TEXT,
            item_count      INTEGER NOT NULL DEFAULT 0,
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (digest_date, category)
        );
        CREATE INDEX IF NOT EXISTS idx_industry_digest_date
            ON industry_daily_digest (digest_date DESC, category);
        """
    )


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    migrate_games_platform_check(conn)
    migrate_indexes(conn)
    migrate_industry_enrich(conn)
    migrate_industry_enrich_status_check(conn)
    conn.commit()


def is_empty(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT COUNT(*) AS c FROM games").fetchone()
    return int(row["c"]) == 0
