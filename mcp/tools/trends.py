"""Platform trend and TapTap ranking queries."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DEFAULT_DB = Path(__file__).resolve().parent.parent.parent / "data" / "game_intel.db"

RANKING_CATEGORIES = ["hot", "played", "reserve", "sell", "new", "exclusive"]


def get_platform_trends(
    platform: str,
    days: int = 7,
    *,
    db_path: str | None = None,
) -> dict[str, Any]:
    """
    Aggregate price/rating/player trends for a platform over N days.
    """
    conn = sqlite3.connect(db_path or str(DEFAULT_DB))
    conn.row_factory = sqlite3.Row
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    try:
        price_changes = conn.execute(
            """
            SELECT g.title, g.platform_id,
                   MIN(ps.price) AS min_price, MAX(ps.price) AS max_price,
                   COUNT(ps.id) AS snapshots
            FROM games g
            JOIN price_snapshots ps ON ps.game_id = g.id
            WHERE g.platform = ? AND ps.captured_at >= ?
            GROUP BY g.id
            HAVING snapshots > 1
            ORDER BY (max_price - min_price) DESC
            LIMIT 20
            """,
            (platform, since),
        ).fetchall()

        free_games = conn.execute(
            """
            SELECT g.title, g.platform_id, ps.captured_at
            FROM games g
            JOIN price_snapshots ps ON ps.game_id = g.id
            WHERE g.platform = ? AND ps.is_free = 1 AND ps.captured_at >= ?
            ORDER BY ps.captured_at DESC
            LIMIT 20
            """,
            (platform, since),
        ).fetchall()

        news_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM news_items WHERE platform=? AND captured_at>=?",
            (platform, since),
        ).fetchone()["cnt"]

        return {
            "platform": platform,
            "days": days,
            "price_movers": [dict(r) for r in price_changes],
            "recent_free": [dict(r) for r in free_games],
            "news_count": news_count,
        }
    finally:
        conn.close()


def get_taptap_rankings(
    category: str = "hot",
    *,
    limit: int = 20,
    db_path: str | None = None,
) -> dict[str, Any]:
    """
    Return latest TapTap ranking snapshot for a category.

    category: hot | played | reserve | sell | new | exclusive
    """
    if category not in RANKING_CATEGORIES:
        return {
            "error": f"unknown category: {category}",
            "valid_categories": RANKING_CATEGORIES,
        }

    conn = sqlite3.connect(db_path or str(DEFAULT_DB))
    conn.row_factory = sqlite3.Row
    try:
        latest = conn.execute(
            """
            SELECT MAX(captured_at) AS ts FROM rankings
            WHERE platform='taptap' AND category=?
            """,
            (category,),
        ).fetchone()["ts"]

        if not latest:
            return {"category": category, "snapshot_at": None, "rankings": []}

        rows = conn.execute(
            """
            SELECT rank, platform_id, title, score, extra_json, captured_at
            FROM rankings
            WHERE platform='taptap' AND category=? AND captured_at=?
            ORDER BY rank ASC
            LIMIT ?
            """,
            (category, latest, limit),
        ).fetchall()

        return {
            "category": category,
            "snapshot_at": latest,
            "rankings": [
                {
                    **dict(r),
                    "extra": json.loads(r["extra_json"]) if r["extra_json"] else {},
                }
                for r in rows
            ],
        }
    finally:
        conn.close()
