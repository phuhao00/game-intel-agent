"""Query game by platform and platform-specific ID."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

DEFAULT_DB = Path(__file__).resolve().parent.parent.parent / "data" / "game_intel.db"


def _connect(db_path: str | None = None) -> sqlite3.Connection:
    path = db_path or str(DEFAULT_DB)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def get_game_by_platform(
    platform: str,
    game_id: str,
    *,
    db_path: str | None = None,
) -> dict[str, Any]:
    """
    Fetch unified game record with latest price, rating, and tags.

    Args:
        platform: steam | epic | taptap | gog | xbox | psn | itch
        game_id:  Steam appid / Epic namespace:offerId / TapTap app id
    """
    conn = _connect(db_path)
    try:
        game = conn.execute(
            "SELECT * FROM games WHERE platform=? AND platform_id=?",
            (platform, game_id),
        ).fetchone()
        if not game:
            return {"found": False, "platform": platform, "platform_id": game_id}

        gid = game["id"]
        price = conn.execute(
            "SELECT * FROM price_snapshots WHERE game_id=? ORDER BY captured_at DESC LIMIT 1",
            (gid,),
        ).fetchone()
        rating = conn.execute(
            "SELECT * FROM ratings WHERE game_id=? ORDER BY captured_at DESC LIMIT 1",
            (gid,),
        ).fetchone()
        tags = [
            r["tag"]
            for r in conn.execute(
                "SELECT tag, tag_type FROM tags WHERE game_id=?", (gid,)
            ).fetchall()
        ]
        players = conn.execute(
            "SELECT * FROM player_stats WHERE game_id=? ORDER BY captured_at DESC LIMIT 1",
            (gid,),
        ).fetchone()

        return {
            "found": True,
            "game": dict(game),
            "latest_price": dict(price) if price else None,
            "latest_rating": dict(rating) if rating else None,
            "tags": tags,
            "latest_players": dict(players) if players else None,
        }
    finally:
        conn.close()
