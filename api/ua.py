"""User-acquisition (买量) intelligence — config-driven APIs + news refresh."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from api.db import ROOT, connect

logger = logging.getLogger(__name__)

DATA_DIR = ROOT / "data"
PLATFORMS_PATH = DATA_DIR / "ua_platforms.json"
TRENDS_PATH = DATA_DIR / "ua_trends.json"
NEWS_FEEDS_PATH = DATA_DIR / "ua_news_feeds.json"

UA_NEWS_PLATFORM = "ua"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("failed to load %s: %s", path, exc)
        return {}


def get_platforms() -> dict[str, Any]:
    raw = _load_json(PLATFORMS_PATH)
    return {
        "platforms": raw.get("platforms", []),
        "updated_at": raw.get("updated_at"),
        "disclaimer": raw.get(
            "disclaimer",
            "平台目录为规则配置，不含具体 spend 金额。",
        ),
        "source": "data/ua_platforms.json",
    }


def get_trends() -> dict[str, Any]:
    raw = _load_json(TRENDS_PATH)
    conn = connect()
    try:
        news_count = conn.execute(
            "SELECT COUNT(*) AS c FROM news_items WHERE platform=?",
            (UA_NEWS_PLATFORM,),
        ).fetchone()["c"]
    finally:
        conn.close()
    return {
        "period": raw.get("period", "2024–2026"),
        "disclaimer": raw.get(
            "disclaimer",
            "方向性行业观察，非实时 spend 数据。",
        ),
        "trends": raw.get("trends", []),
        "ua_news_count": news_count,
        "source": "data/ua_trends.json",
    }


def _normalize_tag(tag: str) -> str:
    return tag.strip().lower()


def _tag_aliases() -> dict[str, list[str]]:
    return {
        "rpg": ["rpg", "角色扮演", "arpg", "mmorpg"],
        "mmo": ["mmo", "mmorpg", "大型多人在线"],
        "卡牌": ["卡牌", "card", "ccg", "tcg"],
        "休闲": ["休闲", "casual", "超休闲", "hyper casual"],
        "二次元": ["二次元", "anime", "gacha"],
        "slg": ["slg", "策略", "strategy", "4x"],
        "独立": ["独立", "indie", "pc"],
        "Roguelike": ["roguelike", "rogue-like", "肉鸽"],
        "射击": ["射击", "fps", "shooter"],
        "模拟": ["模拟", "simulation", "sim"],
        "棋牌": ["棋牌", "棋牌类"],
        "竞技": ["竞技", "moba", "pvp"],
        "社交": ["社交", "social"],
        "女性向": ["女性向", "女性"],
    }


def _expand_tags(tags: list[str]) -> set[str]:
    aliases = _tag_aliases()
    out: set[str] = set()
    for tag in tags:
        key = _normalize_tag(tag)
        out.add(key)
        for canon, variants in aliases.items():
            if key in {_normalize_tag(v) for v in variants} or key == _normalize_tag(canon):
                out.add(_normalize_tag(canon))
                out.update(_normalize_tag(v) for v in variants)
    return out


def _genre_match_score(platform_genres: list[str], query_tags: set[str]) -> float:
    if not query_tags:
        return 0.0
    score = 0.0
    for genre in platform_genres:
        g = _normalize_tag(genre)
        for tag in query_tags:
            if tag in g or g in tag:
                score += 1.0
            elif any(tag in _normalize_tag(v) or _normalize_tag(v) in tag for v in [genre]):
                score += 0.5
    return score


def get_recommendations(tags: list[str] | None = None) -> dict[str, Any]:
    raw = _load_json(PLATFORMS_PATH)
    platforms = raw.get("platforms", [])
    query_tags = _expand_tags(tags or [])

    scored: list[dict[str, Any]] = []
    for idx, plat in enumerate(platforms):
        genres = plat.get("genres") or []
        match = _genre_match_score(genres, query_tags)
        base_priority = len(platforms) - idx
        priority = round(match * 25 + base_priority * 0.5, 1)
        if not query_tags:
            priority = round(base_priority, 1)
        scored.append(
            {
                "platform_id": plat.get("id"),
                "name": plat.get("name"),
                "priority": priority,
                "match_score": round(match, 1),
                "bid_modes": plat.get("bid_modes") or [],
                "regions": plat.get("regions") or [],
                "reason": _recommend_reason(plat, query_tags, match),
            }
        )

    scored.sort(key=lambda x: x["priority"], reverse=True)

    bid_dist: dict[str, int] = {}
    for item in scored[:5]:
        for mode in item.get("bid_modes") or []:
            bid_dist[mode] = bid_dist.get(mode, 0) + 1

    return {
        "tags": tags or [],
        "recommendations": scored,
        "bid_mode_distribution": [
            {"mode": k, "count": v} for k, v in sorted(bid_dist.items(), key=lambda x: -x[1])
        ],
        "disclaimer": "基于平台适用品类规则匹配，非真实投放效果数据。",
        "source": "data/ua_platforms.json",
    }


def _recommend_reason(plat: dict[str, Any], query_tags: set[str], match: float) -> str:
    if not query_tags:
        return plat.get("summary") or "通用买量渠道"
    if match >= 2:
        matched = [g for g in plat.get("genres") or [] if _normalize_tag(g) in query_tags or any(
            _normalize_tag(g) in t or t in _normalize_tag(g) for t in query_tags
        )]
        genre_hint = "、".join(matched[:3]) if matched else "品类"
        return f"与 {genre_hint} 标签匹配度高；{plat.get('summary', '')}"
    if match >= 1:
        return f"部分品类契合；{plat.get('summary', '')}"
    return f"匹配度较低，可作为补充渠道；{plat.get('summary', '')}"


def get_ua_news(limit: int = 30) -> dict[str, Any]:
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT n.*, g.title AS game_title
            FROM news_items n
            LEFT JOIN games g ON g.id = n.game_id
            WHERE n.platform = ?
            ORDER BY COALESCE(n.published_at, n.captured_at) DESC
            LIMIT ?
            """,
            (UA_NEWS_PLATFORM, limit),
        ).fetchall()
        return {
            "items": [dict(r) for r in rows],
            "platform_filter": UA_NEWS_PLATFORM,
            "source": "news_items (ua_news spider RSS)",
        }
    finally:
        conn.close()


def load_news_feeds() -> list[dict[str, Any]]:
    raw = _load_json(NEWS_FEEDS_PATH)
    return list(raw.get("feeds") or [])
