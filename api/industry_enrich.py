"""Industry news enrichment — translate, analyze, categorize, daily digest."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from api.db import ROOT, connect, init_schema

logger = logging.getLogger(__name__)

CONFIG_PATH = ROOT / "data" / "industry_intel_feeds.json"
INDUSTRY_PLATFORM = "industry"
_CATEGORIES = ("producer", "direction", "company", "general")
_CATEGORY_LABELS = {
    "producer": "制作人动向",
    "direction": "方向实验",
    "company": "公司战略",
    "general": "综合",
}
_ZH_RE = re.compile(r"[\u4e00-\u9fff]")
_EN_RE = re.compile(r"[a-zA-Z]")
_STATUS_DONE = frozenset({"done", "skipped"})
_RETRYABLE_HTTP = frozenset({429, 500, 502, 503, 504})


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _entity_pool() -> list[str]:
    cfg = _load_config()
    rules = cfg.get("classification") or {}
    names: list[str] = []
    for keywords in rules.values():
        for kw in keywords:
            if kw[0].isupper() or _ZH_RE.search(kw):
                names.append(kw)
    # de-dupe preserving order
    seen: set[str] = set()
    out: list[str] = []
    for n in names:
        key = n.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(n)
    return out[:60]


def _is_mostly_chinese(text: str) -> bool:
    if not text.strip():
        return False
    zh = len(_ZH_RE.findall(text))
    return zh >= max(3, len(text) // 8)


def _needs_translation(title: str, summary: str) -> bool:
    """Return False when content is already Chinese or too short to translate."""
    blob = f"{title} {summary}".strip()
    if not blob:
        return False
    if _is_mostly_chinese(title) or _is_mostly_chinese(summary):
        return False
    en_chars = len(_EN_RE.findall(blob))
    if en_chars < 12 and len(blob) < 40:
        return False
    return True


def _resolve_model() -> str:
    explicit = os.environ.get("INDUSTRY_ENRICH_MODEL") or os.environ.get("OPENAI_MODEL")
    if explicit:
        return explicit
    base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
    if "openai.com" in base:
        return "gpt-4o-mini"
    return "qwen3.8-flash"


def _extract_entities_heuristic(blob: str) -> list[str]:
    pool = _entity_pool()
    hay = blob.lower()
    matched = [n for n in pool if n.lower() in hay]
    return matched[:8]


def _llm_chat_json(system: str, user: str, *, retries: int = 3) -> dict[str, Any]:
    import time
    from urllib import error, request

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return {"ok": False, "error": "no_api_key"}

    base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = _resolve_model()
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.35,
        "response_format": {"type": "json_object"},
    }
    last_error = "unknown"
    for attempt in range(retries):
        body = json.dumps(payload).encode("utf-8")
        req = request.Request(
            f"{base}/chat/completions",
            data=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            raw = data["choices"][0]["message"]["content"].strip()
            parsed = json.loads(raw)
            return {"ok": True, "data": parsed, "model": model}
        except error.HTTPError as exc:
            last_error = f"HTTP {exc.code}: {exc.reason}"
            if exc.code not in _RETRYABLE_HTTP or attempt >= retries - 1:
                return {"ok": False, "error": last_error, "model": model}
            time.sleep(1.5 * (attempt + 1))
        except (error.URLError, TimeoutError, KeyError, json.JSONDecodeError) as exc:
            last_error = str(exc)
            if attempt >= retries - 1:
                return {"ok": False, "error": last_error, "model": model}
            time.sleep(1.5 * (attempt + 1))
    return {"ok": False, "error": last_error, "model": model}


def _llm_enrich_item(
    *,
    title: str,
    summary: str,
    category: str,
) -> dict[str, Any]:
    cat_label = _CATEGORY_LABELS.get(category, category)
    prompt = (
        "你是游戏行业情报分析师。将下列英文/混合资讯翻译并简要分析。\n"
        "返回 JSON 对象，字段：\n"
        '- title_zh: 中文标题（若已是中文则润色即可）\n'
        '- summary_zh: 中文摘要（80–180字，去掉 [tag] 前缀类元数据）\n'
        '- analysis_zh: 1–2句中文，说明对「'
        f"{cat_label}"
        "」为何重要\n"
        '- tags: 字符串数组，2–4个中文标签\n'
        '- entities: 字符串数组，提及的公司/人物名\n'
        "禁止编造未出现的事实。\n\n"
        f"分类：{cat_label}\n"
        f"标题：{title}\n"
        f"摘要：{summary or '（无）'}"
    )
    result = _llm_chat_json(
        "只输出合法 JSON，不要 markdown。",
        prompt,
    )
    if not result.get("ok"):
        return result
    data = result["data"]
    return {
        "ok": True,
        "title_zh": (data.get("title_zh") or "").strip() or None,
        "summary_zh": (data.get("summary_zh") or "").strip() or None,
        "analysis_zh": (data.get("analysis_zh") or "").strip() or None,
        "tags": [str(t) for t in (data.get("tags") or [])][:6],
        "entities": [str(e) for e in (data.get("entities") or [])][:8],
    }


def _upsert_enrichment(
    conn,
    *,
    news_id: int,
    title_zh: str | None,
    summary_zh: str | None,
    analysis_zh: str | None,
    tags: list[str],
    entities: list[str],
    status: str,
) -> None:
    conn.execute(
        """
        INSERT INTO industry_intel_enriched
            (news_id, title_zh, summary_zh, analysis_zh, tags_json, entities_json,
             status, enriched_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'))
        ON CONFLICT(news_id) DO UPDATE SET
            title_zh=excluded.title_zh,
            summary_zh=excluded.summary_zh,
            analysis_zh=excluded.analysis_zh,
            tags_json=excluded.tags_json,
            entities_json=excluded.entities_json,
            status=excluded.status,
            enriched_at=excluded.enriched_at
        """,
        (
            news_id,
            title_zh,
            summary_zh,
            analysis_zh,
            json.dumps(tags, ensure_ascii=False) if tags else None,
            json.dumps(entities, ensure_ascii=False) if entities else None,
            status,
        ),
    )


def _write_enrichment(
    *,
    news_id: int,
    title_zh: str | None,
    summary_zh: str | None,
    analysis_zh: str | None,
    tags: list,
    entities: list,
    status: str,
) -> None:
    """Persist enrichment in a short-lived connection (no lock during LLM)."""
    conn = connect()
    init_schema(conn)
    try:
        _upsert_enrichment(
            conn,
            news_id=news_id,
            title_zh=title_zh,
            summary_zh=summary_zh,
            analysis_zh=analysis_zh,
            tags=tags,
            entities=entities,
            status=status,
        )
        conn.commit()
    finally:
        conn.close()


def enrich_one_row(
    row,
    *,
    force: bool = False,
    retry_failed: bool = False,
) -> dict[str, Any]:
    """Enrich a single news row. Idempotent when status=done/skipped unless force=True."""
    if hasattr(row, "keys") and not isinstance(row, dict):
        row = {k: row[k] for k in row.keys()}
    news_id = int(row["id"])
    if not force:
        conn = connect()
        init_schema(conn)
        try:
            existing = conn.execute(
                "SELECT status FROM industry_intel_enriched WHERE news_id = ?",
                (news_id,),
            ).fetchone()
        finally:
            conn.close()
        if existing:
            st = existing["status"]
            if st in _STATUS_DONE:
                return {"news_id": news_id, "skipped": True, "status": st}
            if st == "failed" and not retry_failed:
                return {"news_id": news_id, "skipped": True, "status": st}

    title = (row["title"] or "").strip()
    summary = (row["summary"] or "").strip()
    category = row.get("category") or row.get("platform_id") or "general"
    blob = f"{title} {summary}"

    enabled = _env_bool("INDUSTRY_ENRICH_ENABLED", True)
    has_key = bool(os.environ.get("OPENAI_API_KEY"))

    if not _needs_translation(title, summary):
        entities = _extract_entities_heuristic(blob)
        _write_enrichment(
            news_id=news_id,
            title_zh=title if title else None,
            summary_zh=summary if summary else None,
            analysis_zh=None,
            tags=[],
            entities=entities,
            status="skipped",
        )
        return {"news_id": news_id, "status": "skipped", "reason": "no_translation_needed"}

    if not enabled:
        entities = _extract_entities_heuristic(blob)
        _write_enrichment(
            news_id=news_id,
            title_zh=None,
            summary_zh=None,
            analysis_zh=None,
            tags=[],
            entities=entities,
            status="pending",
        )
        return {"news_id": news_id, "status": "pending", "reason": "disabled"}

    if not has_key:
        entities = _extract_entities_heuristic(blob)
        _write_enrichment(
            news_id=news_id,
            title_zh=None,
            summary_zh=None,
            analysis_zh=None,
            tags=[],
            entities=entities,
            status="pending",
        )
        return {"news_id": news_id, "status": "pending", "reason": "no_api_key"}

    # LLM call runs without holding a SQLite connection (avoids API-wide DB locks).
    llm = _llm_enrich_item(title=title, summary=summary, category=category)
    if not llm.get("ok"):
        entities = _extract_entities_heuristic(blob)
        _write_enrichment(
            news_id=news_id,
            title_zh=title if _is_mostly_chinese(title) else None,
            summary_zh=summary if _is_mostly_chinese(summary) else None,
            analysis_zh=None,
            tags=[],
            entities=entities,
            status="failed",
        )
        return {"news_id": news_id, "status": "failed", "error": llm.get("error")}

    entities = llm.get("entities") or _extract_entities_heuristic(blob)
    _write_enrichment(
        news_id=news_id,
        title_zh=llm.get("title_zh") or (title if _is_mostly_chinese(title) else None),
        summary_zh=llm.get("summary_zh")
        or (summary if _is_mostly_chinese(summary) else None),
        analysis_zh=llm.get("analysis_zh"),
        tags=llm.get("tags") or [],
        entities=entities,
        status="done",
    )
    return {"news_id": news_id, "status": "done"}


def get_translation_stats() -> dict[str, int]:
    """Counts enrichment rows by status for industry news."""
    conn = connect()
    init_schema(conn)
    try:
        total = conn.execute(
            "SELECT COUNT(*) AS c FROM news_items WHERE platform = ?",
            (INDUSTRY_PLATFORM,),
        ).fetchone()["c"]
        by_status: dict[str, int] = {
            "pending": 0,
            "done": 0,
            "failed": 0,
            "skipped": 0,
            "none": 0,
        }
        rows = conn.execute(
            """
            SELECT COALESCE(e.status, 'none') AS status, COUNT(*) AS c
            FROM news_items n
            LEFT JOIN industry_intel_enriched e ON e.news_id = n.id
            WHERE n.platform = ?
            GROUP BY COALESCE(e.status, 'none')
            """,
            (INDUSTRY_PLATFORM,),
        ).fetchall()
        for r in rows:
            by_status[r["status"]] = int(r["c"])
        return {"total": total, **by_status}
    finally:
        conn.close()


def _fetch_pending_rows(
    conn,
    *,
    batch: int,
    force: bool,
    retry_failed: bool,
) -> list:
    if force:
        return conn.execute(
            """
            SELECT n.id, n.platform_id AS category, n.title, n.summary
            FROM news_items n
            WHERE n.platform = ?
            ORDER BY COALESCE(n.published_at, n.captured_at) DESC
            LIMIT ?
            """,
            (INDUSTRY_PLATFORM, batch),
        ).fetchall()

    if retry_failed:
        status_clause = "e.status = 'failed'"
    else:
        status_clause = "(e.news_id IS NULL OR e.status = 'pending')"
    return conn.execute(
        f"""
        SELECT n.id, n.platform_id AS category, n.title, n.summary
        FROM news_items n
        LEFT JOIN industry_intel_enriched e ON e.news_id = n.id
        WHERE n.platform = ?
          AND {status_clause}
        ORDER BY COALESCE(n.published_at, n.captured_at) DESC
        LIMIT ?
        """,
        (INDUSTRY_PLATFORM, batch),
    ).fetchall()


def enrich_pending(
    *,
    limit: int | None = None,
    force: bool = False,
    retry_failed: bool = False,
    process_all: bool = False,
) -> dict[str, Any]:
    """Process industry news rows missing done enrichment."""
    import time

    batch = limit or _env_int("INDUSTRY_ENRICH_BATCH", 25, minimum=1)
    max_rounds = _env_int("INDUSTRY_ENRICH_MAX_ROUNDS", 200, minimum=1)
    delay_s = float(os.environ.get("INDUSTRY_ENRICH_DELAY", "0.3"))

    results = {
        "processed": 0,
        "done": 0,
        "pending": 0,
        "failed": 0,
        "skipped": 0,
        "batches": 0,
        "model": _resolve_model(),
    }
    rounds = 0
    while rounds < max_rounds:
        conn = connect()
        init_schema(conn)
        try:
            rows = _fetch_pending_rows(
                conn, batch=batch, force=force, retry_failed=retry_failed
            )
            row_dicts = [{k: row[k] for k in row.keys()} for row in rows]
        finally:
            conn.close()

        if not row_dicts:
            break
        rounds += 1
        results["batches"] = rounds
        logger.info(
            "industry enrich batch %s: %s rows (model=%s)",
            rounds,
            len(row_dicts),
            results["model"],
        )
        for i, row in enumerate(row_dicts):
            outcome = enrich_one_row(
                row,
                force=force,
                retry_failed=retry_failed,
            )
            results["processed"] += 1
            st = outcome.get("status", "unknown")
            if outcome.get("skipped"):
                results["idempotent_skipped"] = results.get("idempotent_skipped", 0) + 1
            elif st in ("done", "pending", "failed", "skipped"):
                results[st] = results.get(st, 0) + 1
            if delay_s > 0 and i < len(row_dicts) - 1:
                time.sleep(delay_s)
        if not process_all:
            break

    stats = get_translation_stats()
    results["remaining"] = stats["pending"] + stats["none"]
    results["failed_remaining"] = stats["failed"]
    results["stats"] = stats
    return results


def build_daily_digest(
    *,
    digest_date: str | None = None,
    category: str | None = None,
) -> dict[str, Any]:
    """Build or refresh daily digest for last-24h items per category."""
    target = digest_date or date.today().isoformat()
    cats = [category] if category and category != "all" else list(_CATEGORIES)
    conn = connect()
    init_schema(conn)
    built: list[dict[str, Any]] = []
    try:
        for cat in cats:
            rows = conn.execute(
                """
                SELECT n.id, n.title, n.url, n.summary, n.published_at,
                       e.title_zh, e.summary_zh, e.analysis_zh, e.tags_json
                FROM news_items n
                LEFT JOIN industry_intel_enriched e ON e.news_id = n.id
                WHERE n.platform = ? AND n.platform_id = ?
                  AND (
                    date(COALESCE(n.published_at, n.captured_at)) = date(?)
                    OR n.captured_at >= datetime(?, '-1 day')
                  )
                ORDER BY COALESCE(n.published_at, n.captured_at) DESC
                LIMIT 80
                """,
                (INDUSTRY_PLATFORM, cat, target, target),
            ).fetchall()

            if not rows:
                continue

            highlights = []
            for r in rows[:12]:
                highlights.append(
                    {
                        "news_id": r["id"],
                        "title": r["title_zh"] or r["title"],
                        "url": r["url"],
                        "analysis": r["analysis_zh"],
                    }
                )

            item_count = len(rows)
            summary_zh = _digest_summary_text(rows, cat)

            conn.execute(
                """
                INSERT INTO industry_daily_digest
                    (digest_date, category, summary_zh, highlights_json, item_count, created_at)
                VALUES (?, ?, ?, ?, ?, datetime('now'))
                ON CONFLICT(digest_date, category) DO UPDATE SET
                    summary_zh=excluded.summary_zh,
                    highlights_json=excluded.highlights_json,
                    item_count=excluded.item_count,
                    created_at=excluded.created_at
                """,
                (
                    target,
                    cat,
                    summary_zh,
                    json.dumps(highlights, ensure_ascii=False),
                    item_count,
                ),
            )
            built.append(
                {
                    "digest_date": target,
                    "category": cat,
                    "item_count": item_count,
                    "summary_zh": summary_zh,
                }
            )
        conn.commit()
        return {"digest_date": target, "built": built}
    finally:
        conn.close()


def _digest_summary_text(rows, category: str) -> str:
    """Template summary; LLM polish when key available."""
    cat_label = _CATEGORY_LABELS.get(category, category)
    titles = [
        (r["title_zh"] or r["title"] or "").strip()
        for r in rows[:8]
        if (r["title_zh"] or r["title"])
    ]
    if not titles:
        return f"【{cat_label}】当日暂无有效条目。"

    bullet = "；".join(titles[:5])
    template = (
        f"【{cat_label} · {len(rows)}条】"
        f"近24小时要点：{bullet}"
        f"{'…' if len(titles) > 5 else ''}"
    )

    if not os.environ.get("OPENAI_API_KEY"):
        return template

    prompt = (
        f"将下列行业资讯标题归纳为一段150字以内的中文日报摘要（分类：{cat_label}）。"
        '返回 JSON：{"summary_zh": "摘要正文"}\n\n'
        + "\n".join(f"- {t}" for t in titles[:10])
    )
    result = _llm_chat_json('只输出 {"summary_zh":"..."} 格式 JSON。', prompt)
    if result.get("ok"):
        data = result["data"]
        if isinstance(data, dict):
            text = (data.get("summary_zh") or data.get("summary") or "").strip()
            if text:
                return text
    return template


def get_digest(
    *,
    digest_date: str | None = None,
    category: str | None = None,
) -> dict[str, Any]:
    target = digest_date or date.today().isoformat()
    conn = connect()
    init_schema(conn)
    try:
        clauses = ["digest_date = ?"]
        params: list[Any] = [target]
        if category and category != "all":
            clauses.append("category = ?")
            params.append(category)
        where = " AND ".join(clauses)
        rows = conn.execute(
            f"""
            SELECT digest_date, category, summary_zh, highlights_json, item_count, created_at
            FROM industry_daily_digest
            WHERE {where}
            ORDER BY category
            """,
            tuple(params),
        ).fetchall()
        items = []
        for r in rows:
            item = dict(r)
            try:
                item["highlights"] = json.loads(item.pop("highlights_json") or "[]")
            except json.JSONDecodeError:
                item["highlights"] = []
            items.append(item)
        return {"digest_date": target, "category": category or "all", "items": items}
    finally:
        conn.close()


def get_weekly_analysis(*, days: int = 7) -> dict[str, Any]:
    conn = connect()
    init_schema(conn)
    try:
        counts: dict[str, int] = {c: 0 for c in _CATEGORIES}
        rows = conn.execute(
            """
            SELECT platform_id AS category, COUNT(*) AS c
            FROM news_items
            WHERE platform = ?
              AND (
                published_at >= datetime('now', ?)
                OR (published_at IS NULL AND captured_at >= datetime('now', ?))
              )
            GROUP BY platform_id
            """,
            (INDUSTRY_PLATFORM, f"-{days} days", f"-{days} days"),
        ).fetchall()
        total = 0
        for r in rows:
            cat = r["category"] or "general"
            counts[cat] = int(r["c"])
            total += int(r["c"])

        enriched = conn.execute(
            """
            SELECT COUNT(*) AS c FROM industry_intel_enriched e
            JOIN news_items n ON n.id = e.news_id
            WHERE n.platform = ? AND e.status = 'done'
              AND e.enriched_at >= datetime('now', ?)
            """,
            (INDUSTRY_PLATFORM, f"-{days} days"),
        ).fetchone()["c"]

        brief = _weekly_brief(counts, total, days)
        return {
            "days": days,
            "total": total,
            "counts": counts,
            "enriched_done": enriched,
            "brief_zh": brief,
            "llm": "ok" if brief and os.environ.get("OPENAI_API_KEY") else "template",
        }
    finally:
        conn.close()


def _weekly_brief(counts: dict[str, int], total: int, days: int) -> str:
    parts = [
        f"{_CATEGORY_LABELS.get(k, k)}{v}条"
        for k, v in counts.items()
        if v > 0
    ]
    template = (
        f"近{days}天共收录{total}条行业资讯。"
        + ("分类：" + "、".join(parts) + "。" if parts else "")
    )
    if not os.environ.get("OPENAI_API_KEY") or total == 0:
        return template

    prompt = (
        f"根据近{days}天游戏行业资讯分类统计，写一段120–200字中文周报简析。"
        f"统计：{json.dumps(counts, ensure_ascii=False)}，合计{total}条。"
        '返回 JSON：{"brief_zh": "简析正文"}。'
        "聚焦制作人动向、玩法趋势、公司战略各有什么信号。禁止编造具体金额/人数。"
    )
    result = _llm_chat_json('只输出 {"brief_zh":"..."} 格式 JSON。', prompt)
    if result.get("ok"):
        data = result["data"]
        if isinstance(data, dict):
            val = data.get("brief_zh") or data.get("brief")
            if isinstance(val, str) and val.strip():
                return val.strip()
    return template


@dataclass
class EnrichJob:
    id: str
    status: str = "queued"
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    results: dict[str, Any] = field(default_factory=dict)
    trigger: str = "manual"


class IndustryEnrichService:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._current: EnrichJob | None = None
        self._last: EnrichJob | None = None

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            stats = None
            try:
                stats = get_translation_stats()
            except Exception as exc:  # noqa: BLE001
                logger.warning("translation stats unavailable: %s", exc)
            return {
                "enabled": _env_bool("INDUSTRY_ENRICH_ENABLED", True),
                "has_api_key": bool(os.environ.get("OPENAI_API_KEY")),
                "model": _resolve_model(),
                "busy": self._current is not None,
                "translation_stats": stats,
                "last_job": asdict(self._last) if self._last else None,
                "current_job": asdict(self._current) if self._current else None,
            }

    def start_enrich(
        self,
        *,
        wait: bool = False,
        trigger: str = "manual",
        limit: int | None = None,
        build_digest: bool = True,
        retry_failed: bool = False,
        process_all: bool = False,
    ) -> EnrichJob:
        with self._lock:
            if self._current is not None:
                raise RuntimeError("行业情报 enrichment 进行中，请稍后再试")
            job = EnrichJob(id=uuid.uuid4().hex[:12], trigger=trigger)
            self._current = job

        def _run() -> None:
            job.started_at = _iso(_utc_now())
            job.status = "running"
            try:
                enrich_result = enrich_pending(
                    limit=limit,
                    retry_failed=retry_failed,
                    process_all=process_all,
                )
                digest_result = None
                if build_digest:
                    digest_result = build_daily_digest()
                job.results = {"enrich": enrich_result, "digest": digest_result}
                job.status = "success"
            except Exception as exc:  # noqa: BLE001
                logger.exception("industry enrich job failed")
                job.status = "failed"
                job.error = str(exc)
            finally:
                job.finished_at = _iso(_utc_now())
                with self._lock:
                    self._last = job
                    self._current = None

        thread = threading.Thread(target=_run, name="industry-enrich", daemon=True)
        thread.start()
        if wait:
            thread.join()
        return job


industry_enrich_service = IndustryEnrichService()
