"""Cross-platform price comparison."""

from __future__ import annotations

from typing import Any

from game_intel_mcp.db import connect


def compare_prices(
    title: str,
    *,
    db_path: str | None = None,
    fuzzy: bool = True,  # noqa: ARG001 — reserved
) -> dict[str, Any]:
    conn = connect(db_path)
    try:
        pattern = f"%{title[:200]}%"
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
            LIMIT 100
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
