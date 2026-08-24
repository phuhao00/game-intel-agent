"""Ranking platform/category catalog for API + Dashboard."""

from __future__ import annotations

RANKING_PLATFORMS: tuple[str, ...] = (
    "steam",
    "epic",
    "taptap",
    "gog",
    "xbox",
    "psn",
    "itch",
)

RANKING_CATEGORIES: dict[str, list[dict[str, str]]] = {
    "steam": [
        {"id": "featured", "label": "精选"},
        {"id": "top_sellers", "label": "畅销榜"},
        {"id": "new", "label": "新品"},
        {"id": "specials", "label": "特惠"},
        {"id": "coming_soon", "label": "即将推出"},
        {"id": "wishlist", "label": "愿望单"},
    ],
    "epic": [
        {"id": "free", "label": "免费"},
        {"id": "popular", "label": "热门"},
    ],
    "taptap": [
        {"id": "hot", "label": "热门"},
        {"id": "played", "label": "热玩"},
        {"id": "new", "label": "新游"},
        {"id": "sell", "label": "热卖"},
        {"id": "reserve", "label": "预约"},
    ],
    "gog": [{"id": "hot", "label": "趋势"}],
    "xbox": [{"id": "gamepass", "label": "Game Pass"}],
    "psn": [
        {"id": "featured", "label": "精选"},
        {"id": "new", "label": "本月上新"},
        {"id": "top", "label": "热门"},
    ],
    "itch": [
        {"id": "featured", "label": "精选"},
        {"id": "new", "label": "新作"},
        {"id": "top", "label": "高评"},
        {"id": "free", "label": "免费"},
    ],
}


def default_category(platform: str) -> str:
    cats = RANKING_CATEGORIES.get(platform)
    return cats[0]["id"] if cats else "hot"
