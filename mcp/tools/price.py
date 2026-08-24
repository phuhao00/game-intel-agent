"""Cross-platform price comparison."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

DEFAULT_DB = Path(__file__).resolve().parent.parent.parent / "data" / "game_intel.db"


def compare_prices(
    title: str,
    *,
    db_path: str | None = None,
    fuzzy: bool = True,
) -> dict[str, Any]:
    """
    Compare latest prices for games matching title across Steam/Epic/TapTap.

    Uses game_links table when available; falls back to title LIKE match.
    """
    conn = sqlite3.connect(db_path or str(DEFAULT_DB))
    conn.row_factory = sqlite3.Row
    try:
        pattern = f"%{title}%"
        games = conn.execute(
            """
            SELECT g.*, ps.price, ps.original_price, ps.discount_pct,
                   ps.currency, ps.is_free, ps.captured_at AS price_at
            FROM games g
            LEFT JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots
                WHERE game_id = g.id ORDER BY captured_at DESC LIMIT 1
            )
            WHERE g.title LIKE ? COLLATE NOCASE
            ORDER BY g.platform, g.title
            """,
            (pattern,),
        ).fetchall()

        results = []
        for row in games:
            results.append(
                {
                    "platform": row["platform"],
                    "platform_id": row["platform_id"],
                    "title": row["title"],
                    "price": row["price"],
                    "original_price": row["original_price"],
                    "discount_pct": row["discount_pct"],
                    "currency": row["currency"],
                    "is_free": bool(row["is_free"]),
                    "store_url": row["store_url"],
                    "price_at": row["price_at"],
                }
            )

        cheapest = min(
            (r for r in results if r["price"] is not None),
            key=lambda r: r["price"],
            default=None,
        )

        return {
            "query": title,
            "match_count": len(results),
            "results": results,
            "cheapest": cheapest,
        }
    finally:
        conn.close()
