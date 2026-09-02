"""Tiny in-process TTL cache for heavy read-only aggregate endpoints.

设计目标：看板首屏与筛选切换秒级响应。
- 仅缓存纯读聚合结果（JSON-safe dict）
- 写路径（爬取完成 / 数据管理 CRUD / 清理）调用 invalidate() 全量失效
- TTL 兜底，防止遗漏失效点导致长期脏数据
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable

_DEFAULT_TTL = float(os.environ.get("GAME_INTEL_CACHE_TTL", "120"))
_MAX_ENTRIES = 256

_lock = threading.Lock()
_store: dict[str, tuple[float, Any]] = {}


def get_or_build(key: str, builder: Callable[[], Any], ttl: float | None = None) -> Any:
    """Return cached value for key, or build + cache it."""
    now = time.monotonic()
    with _lock:
        hit = _store.get(key)
        if hit is not None and hit[0] > now:
            return hit[1]

    value = builder()

    expires = now + (_DEFAULT_TTL if ttl is None else ttl)
    with _lock:
        if len(_store) >= _MAX_ENTRIES:
            # Drop expired first; if still full, drop oldest expiry
            expired = [k for k, (exp, _) in _store.items() if exp <= now]
            for k in expired:
                _store.pop(k, None)
            while len(_store) >= _MAX_ENTRIES:
                oldest = min(_store, key=lambda k: _store[k][0])
                _store.pop(oldest, None)
        _store[key] = (expires, value)
    return value


_warmers: list[Callable[[], None]] = []
_warm_lock = threading.Lock()


def register_warmer(fn: Callable[[], None]) -> None:
    """Register a builder to pre-compute hot aggregates (startup / post-crawl)."""
    _warmers.append(fn)


def warm_caches_async() -> None:
    """Run all warmers in a background daemon thread (single-flight)."""

    def run() -> None:
        if not _warm_lock.acquire(blocking=False):
            return  # a warm pass is already running
        try:
            for fn in list(_warmers):
                try:
                    fn()
                except Exception:  # noqa: BLE001 — warming must never break the app
                    pass
        finally:
            _warm_lock.release()

    threading.Thread(target=run, name="cache-warmer", daemon=True).start()


def invalidate(prefix: str | None = None) -> int:
    """Invalidate all cached aggregates (or those matching prefix)."""
    with _lock:
        if prefix is None:
            n = len(_store)
            _store.clear()
            return n
        keys = [k for k in _store if k.startswith(prefix)]
        for k in keys:
            _store.pop(k, None)
        return len(keys)
