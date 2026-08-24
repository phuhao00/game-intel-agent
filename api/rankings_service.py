"""Ranking snapshot queries — group rows by second-level captured_at batches."""

from __future__ import annotations

import json
import sqlite3
from typing import Any


def snapshot_second_prefix(captured_at: str | None) -> str | None:
    """Collapse microsecond timestamps into a shared snapshot key."""
    if not captured_at:
        return None
    return captured_at[:19]


def latest_snapshot_prefix(
    conn: sqlite3.Connection, platform: str, category: str
) -> tuple[str | None, str | None]:
    """Return (latest captured_at, second-level prefix) for a platform/category."""
    row = conn.execute(
        """
        SELECT MAX(captured_at) AS ts FROM rankings
        WHERE platform=? AND category=?
        """,
        (platform, category),
    ).fetchone()
    ts = row["ts"] if row else None
    prefix = snapshot_second_prefix(ts)
    return ts, prefix


def _resolve_game_id(conn: sqlite3.Connection, row: dict[str, Any]) -> int | None:
    if row.get("game_id"):
        return int(row["game_id"])
    if row.get("resolved_game_id"):
        return int(row["resolved_game_id"])
    platform_id = row.get("platform_id")
    if not platform_id:
        return None
    hit = conn.execute(
        "SELECT id FROM games WHERE platform=? AND platform_id=? LIMIT 1",
        (row.get("platform"), str(platform_id)),
    ).fetchone()
    return int(hit["id"]) if hit else None


def _format_ranking_row(conn: sqlite3.Connection, platform: str, row: dict[str, Any]) -> dict[str, Any]:
    extra_raw = row.get("extra_json")
    extra: dict[str, Any] = {}
    if extra_raw:
        try:
            extra = json.loads(extra_raw)
        except (TypeError, json.JSONDecodeError):
            extra = {}

    title = (row.get("title") or "").strip()
    platform_id = str(row.get("platform_id") or "")
    game_id = _resolve_game_id(conn, row)
    pending = not title and bool(platform_id)

    price = row.get("price")
    is_free = row.get("is_free")
    if is_free:
        price_display: float | None = 0.0
    elif price is not None:
        price_display = float(price)
    else:
        price_display = None

    return {
        "rank": row["rank"],
        "title": title or None,
        "platform": platform,
        "platform_id": platform_id,
        "game_id": game_id,
        "score": row.get("score"),
        "price": price_display,
        "original_price": row.get("original_price"),
        "discount_pct": row.get("discount_pct"),
        "is_free": bool(is_free) if is_free is not None else None,
        "currency": row.get("currency"),
        "cover_url": row.get("cover_url"),
        "store_url": row.get("store_url"),
        "review_label": row.get("review_label"),
        "pending": pending,
        "extra": extra,
        "captured_at": row.get("captured_at"),
    }


def fetch_rankings(
    conn: sqlite3.Connection,
    platform: str,
    category: str,
    limit: int,
) -> tuple[str | None, list[dict[str, Any]]]:
    """Load the latest ranking snapshot with joined game metadata."""
    snapshot_at, prefix = latest_snapshot_prefix(conn, platform, category)
    if not prefix:
        return None, []

    rows = conn.execute(
        """
        SELECT
            rk.rank,
            rk.platform_id,
            rk.platform,
            rk.title AS ranking_title,
            rk.score AS ranking_score,
            rk.game_id,
            rk.extra_json,
            rk.captured_at,
            g.id AS resolved_game_id,
            COALESCE(NULLIF(rk.title, ''), g.title) AS title,
            COALESCE(rk.score, rt.score) AS score,
            g.cover_url,
            g.store_url,
            ps.price,
            ps.original_price,
            ps.discount_pct,
            ps.is_free,
            ps.currency,
            rt.review_label
        FROM rankings rk
        LEFT JOIN games g ON g.id = COALESCE(
            rk.game_id,
            (SELECT id FROM games WHERE platform=rk.platform AND platform_id=rk.platform_id LIMIT 1)
        )
        LEFT JOIN price_snapshots ps ON ps.id = (
            SELECT id FROM price_snapshots WHERE game_id=g.id
            ORDER BY captured_at DESC LIMIT 1
        )
        LEFT JOIN ratings rt ON rt.id = (
            SELECT id FROM ratings WHERE game_id=g.id
            ORDER BY captured_at DESC LIMIT 1
        )
        WHERE rk.platform=? AND rk.category=?
          AND substr(rk.captured_at, 1, 19)=?
        ORDER BY rk.rank ASC
        LIMIT ?
        """,
        (platform, category, prefix, limit),
    ).fetchall()

    out = [_format_ranking_row(conn, platform, dict(r)) for r in rows]
    return snapshot_at, out


def snapshot_counts(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Latest snapshot size per platform/category (second-level grouping)."""
    rows = conn.execute(
        """
        SELECT platform, category, substr(captured_at, 1, 19) AS snap,
               MAX(captured_at) AS snapshot_at, COUNT(*) AS n
        FROM rankings
        GROUP BY platform, category, snap
        """
    ).fetchall()
    best: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = f"{row['platform']}:{row['category']}"
        snap_at = row["snapshot_at"]
        if key not in best or snap_at > best[key]["snapshot_at"]:
            best[key] = {"snapshot_at": snap_at, "count": row["n"]}
    return best
