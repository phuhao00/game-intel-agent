"""Shared DB helpers for MCP tools."""

from __future__ import annotations

from pathlib import Path

from api.db import connect as api_connect


def connect(db_path: str | None = None):
    if db_path:
        return api_connect(Path(db_path).resolve())
    return api_connect()
