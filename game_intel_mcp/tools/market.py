"""Market map & investment brief queries for MCP agents."""

from __future__ import annotations

from typing import Any

from game_intel_mcp.db import connect


def get_market_map(limit: int = 20, *, db_path: str | None = None) -> dict[str, Any]:
    """品类级市场地图：供给/需求/质量指数、机会象限与角色建议。"""
    from api.market import market_map

    conn = connect(db_path)
    try:
        result = market_map(conn, limit=max(4, min(40, limit)))
    finally:
        conn.close()

    # Agent 上下文瘦身：代表作最多 3 款
    for g in result.get("genres", []):
        g["top_games"] = (g.get("top_games") or [])[:3]
    return result


def get_invest_brief(*, db_path: str | None = None) -> dict[str, Any]:
    """投资简报：白话结论卡 + 赛道清单（裁剪版，适合对话式查询）。"""
    from api.invest import invest_summary

    conn = connect(db_path)
    try:
        summary = invest_summary(conn)
    finally:
        conn.close()

    tracks = []
    for t in summary.get("tracks", []):
        tracks.append(
            {
                "plain_name": t.get("plain_name"),
                "subtitle": t.get("subtitle"),
                "tags": t.get("tags"),
                "verdict": t.get("verdict"),
                "verdict_reason": t.get("verdict_reason"),
                "competition": t.get("competition"),
                "avg_score": t.get("avg_score"),
                "confidence": t.get("confidence"),
                "insufficient": t.get("insufficient"),
                "top_games": [
                    {k: g.get(k) for k in ("title", "platform", "score")}
                    for g in (t.get("games") or [])[:3]
                ],
            }
        )
    return {
        "as_of": summary.get("as_of"),
        "empty": summary.get("empty"),
        "message": summary.get("message"),
        "sample": summary.get("sample"),
        "hero_cards": summary.get("hero_cards"),
        "tracks": tracks,
        "risk_notes": summary.get("risk_notes"),
    }
