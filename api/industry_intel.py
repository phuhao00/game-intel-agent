"""Industry intelligence API — producer moves, direction experiments, company strategy."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from api.db import ROOT, connect

logger = logging.getLogger(__name__)

CONFIG_PATH = ROOT / "data" / "industry_intel_feeds.json"
INDUSTRY_PLATFORM = "industry"
_CATEGORY_ORDER = ("producer", "direction", "company", "general")


def _translation_status(item: dict[str, Any]) -> str:
    st = item.get("enrich_status")
    if st == "skipped":
        return "skipped"
    if st == "done" and (item.get("title_zh") or item.get("summary_zh")):
        return "done"
    if st == "failed":
        return "failed"
    if st is None:
        return "pending"
    return st if st in ("pending", "done", "failed", "skipped") else "pending"


def _apply_lang(item: dict[str, Any], lang: str) -> dict[str, Any]:
    """Optionally reshape display fields for lang=en|zh|both (default both)."""
    if lang == "both":
        return item
    out = dict(item)
    if lang == "zh":
        out["display_title"] = out.get("title_zh") or out.get("title")
        out["display_summary"] = out.get("summary_zh") or out.get("summary")
    else:
        out["display_title"] = out.get("title")
        out["display_summary"] = out.get("summary")
    return out


def _load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("industry config load failed: %s", exc)
        return {}


def get_meta() -> dict[str, Any]:
    cfg = _load_config()
    return {
        "categories": cfg.get("categories") or {},
        "feed_count": len(cfg.get("feeds") or []),
        "disclaimer": cfg.get(
            "disclaimer",
            "资讯来自公开 RSS / 官方新闻源。",
        ),
        "source": "data/industry_intel_feeds.json",
    }


def get_news(
    *,
    category: str | None = None,
    q: str | None = None,
    days: int = 30,
    limit: int = 50,
    lang: str = "both",
) -> dict[str, Any]:
    conn = connect()
    try:
        clauses = ["n.platform = ?"]
        params: list[Any] = [INDUSTRY_PLATFORM]

        if category and category != "all":
            clauses.append("n.platform_id = ?")
            params.append(category)

        if q and q.strip():
            clauses.append("(n.title LIKE ? OR n.summary LIKE ?)")
            pattern = f"%{q.strip()[:120]}%"
            params.extend([pattern, pattern])

        if days > 0:
            clauses.append(
                "(n.published_at >= datetime('now', ?) OR "
                "(n.published_at IS NULL AND n.captured_at >= datetime('now', ?)))"
            )
            cutoff = f"-{days} days"
            params.extend([cutoff, cutoff])

        where = " AND ".join(clauses)
        rows = conn.execute(
            f"""
            SELECT n.id, n.platform_id AS category, n.title, n.url, n.summary,
                   n.published_at, n.captured_at,
                   e.title_zh, e.summary_zh, e.analysis_zh,
                   e.tags_json, e.entities_json, e.status AS enrich_status
            FROM news_items n
            LEFT JOIN industry_intel_enriched e ON e.news_id = n.id
            WHERE {where}
            ORDER BY COALESCE(n.published_at, n.captured_at) DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()

        items = []
        lang_mode = lang if lang in ("en", "zh", "both") else "both"
        for r in rows:
            item = dict(r)
            item["translation_status"] = _translation_status(item)
            try:
                item["tags"] = json.loads(item.pop("tags_json") or "[]")
            except json.JSONDecodeError:
                item["tags"] = []
            try:
                item["entities"] = json.loads(item.pop("entities_json") or "[]")
            except json.JSONDecodeError:
                item["entities"] = []
            item.pop("enrich_status", None)
            items.append(_apply_lang(item, lang_mode))

        total = conn.execute(
            f"SELECT COUNT(*) AS c FROM news_items n WHERE {where}",
            tuple(params),
        ).fetchone()["c"]

        return {
            "items": items,
            "total": total,
            "category": category or "all",
            "days": days,
            "q": q,
            "lang": lang_mode,
        }
    finally:
        conn.close()


def get_pulse(*, days: int = 14) -> dict[str, Any]:
    """Aggregated industry pulse by category + hot keywords."""
    conn = connect()
    try:
        by_cat: dict[str, list[dict[str, Any]]] = {c: [] for c in _CATEGORY_ORDER}
        counts: dict[str, int] = {c: 0 for c in _CATEGORY_ORDER}

        rows = conn.execute(
            """
            SELECT platform_id AS category, title, url, summary, published_at, captured_at
            FROM news_items
            WHERE platform = ?
              AND (
                published_at >= datetime('now', ?)
                OR (published_at IS NULL AND captured_at >= datetime('now', ?))
              )
            ORDER BY COALESCE(published_at, captured_at) DESC
            LIMIT 500
            """,
            (INDUSTRY_PLATFORM, f"-{days} days", f"-{days} days"),
        ).fetchall()

        for row in rows:
            cat = row["category"] or "general"
            if cat not in by_cat:
                by_cat[cat] = []
                counts[cat] = 0
            counts[cat] += 1
            if len(by_cat[cat]) < 8:
                by_cat[cat].append(dict(row))

        # Keyword frequency from titles
        word_counts: dict[str, int] = {}
        stop = {
            "the", "a", "an", "and", "or", "for", "to", "of", "in", "on", "with",
            "is", "are", "at", "by", "from", "new", "game", "games", "video",
            "游戏", "的", "了", "与", "在", "和",
        }
        for row in rows:
            title = (row["title"] or "").lower()
            for token in re.findall(r"[\w\u4e00-\u9fff]{3,}", title):
                if token in stop:
                    continue
                word_counts[token] = word_counts.get(token, 0) + 1

        hot_keywords = sorted(word_counts.items(), key=lambda x: -x[1])[:20]

        return {
            "days": days,
            "counts": counts,
            "highlights": by_cat,
            "hot_keywords": [{"term": k, "count": v} for k, v in hot_keywords],
            "total": len(rows),
            "as_of": rows[0]["captured_at"] if rows else None,
        }
    finally:
        conn.close()


def get_company_radar(*, limit: int = 30) -> dict[str, Any]:
    """Company-strategy news with entity mentions."""
    cfg = _load_config()
    entities = (cfg.get("classification") or {}).get("company") or []
    # Keep recognizable company tokens only
    names = [
        e for e in entities
        if e[0].isupper() or any("\u4e00" <= ch <= "\u9fff" for ch in e)
    ][:40]

    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT title, url, summary, published_at, captured_at, platform_id
            FROM news_items
            WHERE platform = ? AND platform_id IN ('company', 'general', 'direction', 'producer')
            ORDER BY COALESCE(published_at, captured_at) DESC
            LIMIT 300
            """,
            (INDUSTRY_PLATFORM,),
        ).fetchall()

        hits: list[dict[str, Any]] = []
        for row in rows:
            blob = f"{row['title']} {row['summary'] or ''}".lower()
            matched = [n for n in names if n.lower() in blob]
            if row["platform_id"] != "company" and not matched:
                continue
            # Drop obvious hardware/deal noise
            title_l = (row["title"] or "").lower()
            if any(x in title_l for x in ("$", "shipped", "below $", "best buy", "amazon has")):
                continue
            item = dict(row)
            item["entities"] = matched[:6]
            hits.append(item)
            if len(hits) >= limit:
                break

        return {"items": hits, "entity_pool_size": len(names)}
    finally:
        conn.close()
