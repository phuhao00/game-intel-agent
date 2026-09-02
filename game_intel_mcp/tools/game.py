"""Query game by platform and platform-specific ID."""

from __future__ import annotations

from typing import Any

from game_intel_mcp.db import connect


def get_game_by_platform(
    platform: str,
    game_id: str,
    *,
    db_path: str | None = None,
) -> dict[str, Any]:
    conn = connect(db_path)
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
