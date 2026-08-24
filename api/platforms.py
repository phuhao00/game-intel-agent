"""Central platform registry — crawl whitelist, labels, colors."""

from __future__ import annotations

# Spider name == platform field value (lowercase)
PLATFORMS: tuple[str, ...] = (
    "steam",
    "epic",
    "taptap",
    "gog",
    "xbox",
    "psn",
    "itch",
)

PLATFORM_LABELS: dict[str, str] = {
    "steam": "Steam",
    "epic": "Epic",
    "taptap": "TapTap",
    "gog": "GOG",
    "xbox": "Xbox",
    "psn": "PlayStation",
    "itch": "itch.io",
}

# Dashboard / charts (hex)
PLATFORM_COLORS: dict[str, str] = {
    "steam": "#66c0f4",
    "epic": "#e8e8e8",
    "taptap": "#16c5a3",
    "gog": "#c272d5",
    "xbox": "#107c10",
    "psn": "#003087",
    "itch": "#fa5c5c",
}

# SQL CHECK fragment for games.platform
PLATFORM_SQL_CHECK = "(" + ", ".join(f"'{p}'" for p in PLATFORMS) + ")"
