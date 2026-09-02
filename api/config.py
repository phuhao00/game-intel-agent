"""Application configuration from environment."""

from __future__ import annotations

import os
from functools import lru_cache


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: str) -> list[str]:
    raw = os.environ.get(name, default)
    return [part.strip() for part in raw.split(",") if part.strip()]


@lru_cache
def settings() -> dict:
    production = os.environ.get("APP_ENV", "").strip().lower() == "production"
    return {
        "production": production,
        "host": os.environ.get("API_HOST", "127.0.0.1" if not production else "0.0.0.0"),
        "port": int(os.environ.get("API_PORT", "8787")),
        "reload": _env_bool("API_RELOAD", not production),
        "workers": max(1, int(os.environ.get("API_WORKERS", "1"))),
        "api_key": os.environ.get("API_KEY", "").strip(),
        "require_api_key": _env_bool("REQUIRE_API_KEY", production),
        "cors_origins": _env_list(
            "CORS_ORIGINS",
            "http://127.0.0.1:5173,http://localhost:5173" if not production else "",
        ),
        "docs_enabled": _env_bool("API_DOCS_ENABLED", not production),
        "purge_tags_on_startup": _env_bool("PURGE_TAGS_ON_STARTUP", not production),
        "crawl_schedule_enabled": _env_bool(
            "CRAWL_SCHEDULE_ENABLED",
            False if production else True,
        ),
    }
