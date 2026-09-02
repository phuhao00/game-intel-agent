"""FastAPI dashboard API — reads SQLite (real crawl data), triggers crawls."""

from __future__ import annotations

import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api import combos as combo_svc
from api.cache import (
    get_or_build,
    invalidate as invalidate_cache,
    register_warmer,
    warm_caches_async,
)
from api.config import settings
from api.crawl_service import PLATFORMS, crawl_service
from api.db import connect, db_path, init_schema, is_empty
from api.db_admin import (
    create_row,
    delete_row,
    delete_rows_batch,
    get_db_stats,
    list_rows,
    platform_distribution,
    truncate_table,
    update_row,
)
from api.logging_config import setup_logging
from api.security import ApiKeyMiddleware
from api.tag_cleanup import purge_junk_tags
from api.invest import invest_dashboard, invest_picks, invest_summary, invest_thesis
from api.market import market_map
from api.platforms import PLATFORM_LABELS
from api.rankings_meta import RANKING_CATEGORIES, RANKING_PLATFORMS, default_category
from api.rankings_service import fetch_rankings, snapshot_counts
from api.seed import seed_demo_data
from api import industry_intel as industry_svc
from api import ua as ua_svc
from api.industry_enrich import (
    build_daily_digest,
    get_digest,
    get_weekly_analysis,
    industry_enrich_service,
)
from api.industry_intel_service import industry_intel_service
from api.ua_service import ua_news_service

setup_logging()
logger = logging.getLogger(__name__)


def _demo_seed_enabled() -> bool:
    """Fake seed/enrich only when explicitly opted in — never by default."""
    return os.environ.get("FORCE_DEMO_SEED", "").strip().lower() in {"1", "true", "yes"}


class ScheduleUpdate(BaseModel):
    enabled: bool | None = None
    interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    max_concurrency: int | None = Field(default=None, ge=1, le=8)


class DbRowPayload(BaseModel):
    """Generic row body — only whitelist fields are applied per table."""

    data: dict[str, Any] = Field(default_factory=dict)


class DbBatchDelete(BaseModel):
    ids: list[int] = Field(..., min_length=1, max_length=200)
    confirm_cascade: bool = False


class ComboIdeaCreate(BaseModel):
    title: str | None = None
    tags: list[str] = Field(..., min_length=2)
    rationale: str | None = None
    source: str = "user"
    score_hint: float | None = None


def ensure_db() -> dict[str, Any]:
    conn = connect()
    try:
        init_schema(conn)
        combo_svc.ensure_combo_schema(conn)
        junk_cleanup = {"skipped": True}
        if settings()["purge_tags_on_startup"]:
            junk_cleanup = purge_junk_tags(conn)
        result: dict[str, Any] = {
            "seeded": False,
            "empty": is_empty(conn),
            "demo_seed": False,
            "message": None,
            "junk_cleanup": junk_cleanup,
        }
        if _demo_seed_enabled():
            if is_empty(conn):
                result = seed_demo_data(conn)
                result["demo_seed"] = True
                result["junk_cleanup"] = junk_cleanup
            enrich = combo_svc.enrich_combo_demo_data(conn)
            result["combo_enrich"] = enrich
            result["demo_seed"] = True
        else:
            result["message"] = (
                "暂无真实数据，请先爬取"
                if result["empty"]
                else "使用真实爬取数据（演示造数已关闭）"
            )
            result["combo_enrich"] = {"skipped": True, "reason": "FORCE_DEMO_SEED not set"}
        return result
    finally:
        conn.close()


def _warm_hot_aggregates() -> None:
    """Pre-compute the heaviest dashboard aggregates so first paint is instant."""
    invest_summary_api()
    market_map_api(limit=24)
    invest_board()
    overview()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_db()
    crawl_service.start_scheduler()
    ua_news_service.start_scheduler()
    industry_intel_service.start_scheduler()
    register_warmer(_warm_hot_aggregates)
    warm_caches_async()
    try:
        yield
    finally:
        industry_intel_service.stop_scheduler()
        ua_news_service.stop_scheduler()
        crawl_service.stop_scheduler()


_cfg = settings()
app = FastAPI(
    title="Game Intel Dashboard API",
    version="0.2.0",
    lifespan=lifespan,
    docs_url="/docs" if _cfg["docs_enabled"] else None,
    redoc_url="/redoc" if _cfg["docs_enabled"] else None,
)
app.add_middleware(ApiKeyMiddleware)
_cors_origins = _cfg["cors_origins"] or (["*"] if not _cfg["production"] else [])
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=bool(_cors_origins and _cors_origins != ["*"]),
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


def _row(r) -> dict[str, Any]:
    return dict(r) if r is not None else {}


def _with_conn(fn, *args, **kwargs):
    """Run an aggregate builder with a short-lived connection."""
    conn = connect()
    try:
        return fn(conn, *args, **kwargs)
    finally:
        conn.close()


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "service": "game-intel-dashboard",
        "db_path": str(db_path()),
        "production": settings()["production"],
    }


@app.get("/api/health/live")
def health_live():
    return {"ok": True, "service": "game-intel-dashboard"}


@app.get("/api/health/ready")
def health_ready():
    checks: dict[str, str] = {}
    try:
        conn = connect()
        conn.execute("SELECT 1")
        row = conn.execute("SELECT COUNT(*) AS c FROM games").fetchone()
        checks["database"] = f"ok ({int(row['c'])} games)"
        conn.close()
    except sqlite3.Error as exc:
        checks["database"] = f"error: {exc}"
        return JSONResponse(
            status_code=503,
            content={"ok": False, "checks": checks},
        )

    crawl = crawl_service.get_status()
    checks["crawl_scheduler"] = "enabled" if crawl.get("schedule_enabled") else "disabled"
    checks["last_crawl"] = crawl.get("last_success_at") or "never"
    if crawl.get("busy"):
        checks["crawl_job"] = "running"
    elif crawl.get("last_job") and crawl["last_job"].get("status") == "degraded":
        checks["crawl_job"] = "degraded"

    return {"ok": True, "checks": checks, "db_path": str(db_path())}


@app.post("/api/seed")
def reseed(force: bool = False):
    """Demo seed — only when FORCE_DEMO_SEED=1. Prefer real crawl otherwise."""
    if not _demo_seed_enabled():
        raise HTTPException(
            status_code=403,
            detail=(
                "演示造数已默认关闭。如需写入假数据，请设置环境变量 FORCE_DEMO_SEED=1 后重试；"
                "正常使用请侧栏「立即更新」爬取真实商店数据。"
            ),
        )
    conn = connect()
    try:
        init_schema(conn)
        if force:
            combo_svc.ensure_combo_schema(conn)
            for table in (
                "player_stats",
                "price_snapshots",
                "ratings",
                "tags",
                "news_items",
                "rankings",
                "game_links",
                "combo_ideas",
                "games",
            ):
                conn.execute(f"DELETE FROM {table}")
            conn.commit()
        elif not is_empty(conn):
            enrich = combo_svc.enrich_combo_demo_data(conn)
            return {
                "seeded": False,
                "message": "数据库已有数据，传 force=true 可重置演示数据",
                "combo_enrich": enrich,
            }
        seeded = seed_demo_data(conn)
        seeded["combo_enrich"] = combo_svc.enrich_combo_demo_data(conn)
        invalidate_cache()
        return seeded
    finally:
        conn.close()


@app.post("/api/db/seed")
def db_seed(force: bool = Query(False, description="true=清空后重新写入演示数据（需 FORCE_DEMO_SEED=1）")):
    """Alias of /api/seed — blocked unless FORCE_DEMO_SEED=1."""
    return reseed(force=force)


@app.get("/api/db/stats")
def db_stats():
    """Table counts, db file size, platform distribution, recent timestamps."""
    return get_db_stats()


@app.post("/api/db/cleanup-junk-tags")
def db_cleanup_junk_tags():
    """Delete historical store-feature junk tags (Family Sharing / 云存档 / Steam 成就…)."""
    conn = connect()
    try:
        result = purge_junk_tags(conn)
        invalidate_cache()
        return result
    finally:
        conn.close()


@app.get("/api/db/tables/{table}")
def db_table_list(
    table: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: str | None = None,
    platform: str | None = None,
):
    """Paginated row list for a whitelisted table."""
    return list_rows(table, page=page, page_size=page_size, q=q, platform=platform)


@app.post("/api/db/tables/{table}")
def db_table_create(table: str, body: DbRowPayload):
    """Insert a row (whitelist fields only)."""
    result = create_row(table, body.data)
    invalidate_cache()
    return result


@app.put("/api/db/tables/{table}/{row_id}")
def db_table_update(table: str, row_id: int, body: DbRowPayload):
    """Update a row by id (whitelist fields only)."""
    result = update_row(table, row_id, body.data)
    invalidate_cache()
    return result


@app.delete("/api/db/tables/{table}/{row_id}")
def db_table_delete(
    table: str,
    row_id: int,
    confirm_cascade: bool = Query(
        False,
        description="删除 games 且存在关联记录时需为 true",
    ),
):
    """Delete a single row. Games with related rows require confirm_cascade=true."""
    result = delete_row(table, row_id, confirm_cascade=confirm_cascade)
    invalidate_cache()
    return result


@app.post("/api/db/tables/{table}/batch-delete")
def db_table_batch_delete(table: str, body: DbBatchDelete):
    """Batch delete by ids."""
    result = delete_rows_batch(
        table, body.ids, confirm_cascade=body.confirm_cascade
    )
    invalidate_cache()
    return result


@app.post("/api/db/tables/{table}/truncate")
def db_table_truncate(
    table: str,
    confirm: bool = Query(False, description="必须为 true 才会清空"),
):
    """Dangerous: wipe all rows in a table."""
    result = truncate_table(table, confirm=confirm)
    invalidate_cache()
    return result


@app.get("/api/crawl/status")
def crawl_status():
    """Return current/last crawl job and schedule info."""
    return crawl_service.get_status()


@app.put("/api/crawl/schedule")
def crawl_schedule(body: ScheduleUpdate):
    """Enable/disable scheduled crawl or change interval minutes."""
    if body.enabled is None and body.interval_minutes is None and body.max_concurrency is None:
        raise HTTPException(
            status_code=400,
            detail="请提供 enabled、interval_minutes 和/或 max_concurrency",
        )
    return crawl_service.update_schedule(
        enabled=body.enabled,
        interval_minutes=body.interval_minutes,
        max_concurrency=body.max_concurrency,
    )


@app.post("/api/crawl")
def crawl_all(
    wait: bool = Query(False, description="true=同步等待完成；false=后台异步"),
    platforms: str | None = Query(
        None,
        description="逗号分隔平台，如 steam,epic,gog；默认全部",
    ),
):
    """Trigger Scrapy crawl for one or more platforms."""
    selected = None
    if platforms:
        selected = [p.strip() for p in platforms.split(",") if p.strip()]
    try:
        job = crawl_service.start_crawl(platforms=selected, wait=wait, trigger="manual")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "job": {
            "id": job.id,
            "platforms": job.platforms,
            "status": job.status,
            "started_at": job.started_at,
            "finished_at": job.finished_at,
            "error": job.error,
            "results": job.results,
            "trigger": job.trigger,
        },
        "async": not wait,
        "status_url": "/api/crawl/status",
    }


@app.post("/api/crawl/{platform}")
def crawl_platform(
    platform: str,
    wait: bool = Query(False, description="true=同步等待完成；false=后台异步"),
):
    """Trigger Scrapy crawl for a single platform (see PLATFORMS)."""
    name = platform.strip().lower()
    if name not in PLATFORMS:
        raise HTTPException(
            status_code=400,
            detail=f"未知平台: {platform}，可选: {', '.join(PLATFORMS)}",
        )
    try:
        job = crawl_service.start_crawl(platforms=[name], wait=wait, trigger="manual")
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "job": {
            "id": job.id,
            "platforms": job.platforms,
            "status": job.status,
            "started_at": job.started_at,
            "finished_at": job.finished_at,
            "error": job.error,
            "results": job.results,
            "trigger": job.trigger,
        },
        "async": not wait,
        "status_url": "/api/crawl/status",
    }


@app.get("/api/overview")
def overview():
    return get_or_build("overview", _overview_impl)


def _overview_impl():
    conn = connect()
    try:
        by_platform = platform_distribution(conn, "games")
        news_count = conn.execute("SELECT COUNT(*) AS c FROM news_items").fetchone()["c"]
        free_count = conn.execute(
            """
            SELECT COUNT(DISTINCT g.id) AS c
            FROM games g
            JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE ps.is_free = 1
            """
        ).fetchone()["c"]
        avg_discount = conn.execute(
            """
            SELECT ROUND(AVG(ps.discount_pct), 1) AS avg_discount
            FROM games g
            JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE ps.is_free = 0 AND ps.discount_pct > 0
            """
        ).fetchone()["avg_discount"]
        top_players = [
            _row(r)
            for r in conn.execute(
                """
                SELECT g.title, g.platform, ps.player_count, ps.captured_at
                FROM games g
                JOIN player_stats ps ON ps.id = (
                    SELECT id FROM player_stats WHERE game_id=g.id
                    ORDER BY captured_at DESC LIMIT 1
                )
                ORDER BY ps.player_count DESC
                LIMIT 5
                """
            )
        ]
        game_count = sum(p["count"] for p in by_platform)
        tag_n = conn.execute("SELECT COUNT(*) AS c FROM tags").fetchone()["c"]
        as_of = conn.execute("SELECT MAX(updated_at) AS t FROM games").fetchone()["t"]
        return {
            "platforms": by_platform,
            "game_count": game_count,
            "news_count": news_count,
            "free_count": free_count,
            "avg_discount": avg_discount or 0,
            "top_players": top_players,
            "platform_labels": PLATFORM_LABELS,
            "tag_count": tag_n,
            "as_of": as_of,
            "source": "SQLite crawl (Steam / Epic / TapTap / GOG / Xbox / PSN / itch)",
            "empty": game_count == 0,
            "message": (
                None
                if game_count > 0
                else "暂无真实数据，请先爬取（侧栏「立即更新」）"
            ),
        }
    finally:
        conn.close()


@app.get("/api/invest/dashboard")
def invest_board():
    """YC / early-investor insight board — real crawl only."""
    return get_or_build("invest:dashboard", lambda: _with_conn(invest_dashboard))


@app.get("/api/market/map")
def market_map_api(limit: int = Query(24, ge=4, le=40)):
    """市场地图 — 品类供给/需求/质量/机会象限 + 角色行动建议（投资人/开发者/策划）。"""
    return get_or_build(f"market:map:{limit}", lambda: _with_conn(market_map, limit=limit))


@app.get("/api/invest/thesis")
def invest_thesis_api(tags: str | None = Query(None, description="Comma-separated focus tags")):
    """One-click category investment thesis (template or optional LLM)."""
    parts = [t.strip() for t in (tags or "").split(",") if t.strip()]
    conn = connect()
    try:
        return invest_thesis(conn, tags=parts or None)
    finally:
        conn.close()


@app.get("/api/invest/summary")
def invest_summary_api():
    """Plain-language YC summary — hero cards + track list."""
    return get_or_build("invest:summary", lambda: _with_conn(invest_summary))


@app.get("/api/invest/picks")
def invest_picks_api(
    sort: str = Query("opportunity", description="opportunity | new | cross_platform | all"),
    limit: int = Query(24, ge=1, le=60),
):
    """Curated games with plain-language pick reasons."""
    return get_or_build(
        f"invest:picks:{sort}:{limit}",
        lambda: _with_conn(invest_picks, sort=sort, limit=limit),
    )


@app.get("/api/news")
def news(limit: int = Query(20, ge=1, le=100), platform: str | None = None):
    conn = connect()
    try:
        if platform:
            rows = conn.execute(
                """
                SELECT n.*, g.title AS game_title
                FROM news_items n
                LEFT JOIN games g ON g.id = n.game_id
                WHERE n.platform = ?
                ORDER BY COALESCE(n.published_at, n.captured_at) DESC
                LIMIT ?
                """,
                (platform, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT n.*, g.title AS game_title
                FROM news_items n
                LEFT JOIN games g ON g.id = n.game_id
                ORDER BY COALESCE(n.published_at, n.captured_at) DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return {"items": [_row(r) for r in rows]}
    finally:
        conn.close()


@app.get("/api/games")
def list_games(
    platform: str | None = None,
    q: str | None = None,
    limit: int = Query(50, ge=1, le=200),
):
    conn = connect()
    try:
        clauses = ["1=1"]
        params: list[Any] = []
        if platform:
            clauses.append("g.platform = ?")
            params.append(platform)
        if q:
            clauses.append("g.title LIKE ? COLLATE NOCASE")
            params.append(f"%{q}%")
        params.append(limit)
        where = " AND ".join(clauses)
        rows = conn.execute(
            f"""
            SELECT g.*,
                   ps.price, ps.original_price, ps.discount_pct, ps.is_free, ps.currency,
                   r.score, r.review_label, r.review_count,
                   pl.player_count
            FROM games g
            LEFT JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            LEFT JOIN ratings r ON r.id = (
                SELECT id FROM ratings WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            LEFT JOIN player_stats pl ON pl.id = (
                SELECT id FROM player_stats WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE {where}
            ORDER BY COALESCE(pl.player_count, 0) DESC, g.title
            LIMIT ?
            """,
            params,
        ).fetchall()
        return {"games": [_row(r) for r in rows]}
    finally:
        conn.close()


@app.get("/api/games/{game_id}/history")
def game_history(game_id: int, days: int = Query(30, ge=1, le=180)):
    conn = connect()
    try:
        game = conn.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
        if not game:
            return {"found": False, "game_id": game_id}

        prices = [
            _row(r)
            for r in conn.execute(
                """
                SELECT price, original_price, discount_pct, is_free, currency, captured_at
                FROM price_snapshots WHERE game_id=?
                ORDER BY captured_at ASC
                """,
                (game_id,),
            )
        ]
        ratings = [
            _row(r)
            for r in conn.execute(
                """
                SELECT score, review_count, review_label, captured_at
                FROM ratings WHERE game_id=?
                ORDER BY captured_at ASC
                """,
                (game_id,),
            )
        ]
        players = [
            _row(r)
            for r in conn.execute(
                """
                SELECT player_count, captured_at
                FROM player_stats WHERE game_id=?
                ORDER BY captured_at ASC
                """,
                (game_id,),
            )
        ]
        tags = [
            _row(r)
            for r in conn.execute(
                "SELECT tag, tag_type FROM tags WHERE game_id=? ORDER BY tag_type, tag",
                (game_id,),
            )
        ]
        return {
            "found": True,
            "game": _row(game),
            "prices": prices[-days:],
            "ratings": ratings[-days:],
            "players": players[-days:],
            "tags": tags,
        }
    finally:
        conn.close()


@app.get("/api/tags")
def tags_summary(tag_type: str | None = None):
    return get_or_build(f"tags:summary:{tag_type}", lambda: _tags_summary_impl(tag_type))


def _tags_summary_impl(tag_type: str | None = None):
    conn = connect()
    try:
        if tag_type:
            rows = conn.execute(
                """
                SELECT tag, tag_type, COUNT(*) AS count
                FROM tags WHERE tag_type=?
                GROUP BY tag, tag_type
                ORDER BY count DESC, tag
                LIMIT 40
                """,
                (tag_type,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT tag, tag_type, COUNT(*) AS count
                FROM tags
                GROUP BY tag, tag_type
                ORDER BY count DESC, tag
                LIMIT 40
                """
            ).fetchall()

        by_type: dict[str, list] = {"genre": [], "tag": [], "category": []}
        for r in rows:
            item = _row(r)
            by_type.setdefault(item["tag_type"], []).append(item)

        return {"items": [_row(r) for r in rows], "by_type": by_type}
    finally:
        conn.close()


@app.get("/api/trends/predict")
def trend_predict():
    """Heuristic trend scores from genre frequency + recent news + rankings heat."""
    return get_or_build("trends:predict", _trend_predict_impl)


def _trend_predict_impl():
    conn = connect()
    try:
        genres = [
            _row(r)
            for r in conn.execute(
                """
                SELECT t.tag AS genre, COUNT(DISTINCT t.game_id) AS game_count,
                       ROUND(AVG(r.score), 2) AS avg_score
                FROM tags t
                LEFT JOIN ratings r ON r.id = (
                    SELECT id FROM ratings WHERE game_id=t.game_id
                    ORDER BY captured_at DESC LIMIT 1
                )
                WHERE t.tag_type = 'genre'
                GROUP BY t.tag
                ORDER BY game_count DESC
                """
            )
        ]
        news_boost = {
            r["kw"]: r["c"]
            for r in conn.execute(
                """
                SELECT
                  CASE
                    WHEN title LIKE '%射击%' OR title LIKE '%CS%' OR title LIKE '%三角洲%' THEN '射击'
                    WHEN title LIKE '%开放世界%' OR title LIKE '%原神%' OR title LIKE '%法环%' THEN '开放世界'
                    WHEN title LIKE '%二次元%' OR title LIKE '%鸣潮%' OR title LIKE '%绝区零%' THEN '二次元'
                    WHEN title LIKE '%魂%' OR title LIKE '%悟空%' THEN '动作角色扮演'
                    WHEN title LIKE '%恐怖%' OR title LIKE '%Alan%' THEN '恐怖'
                    ELSE '其他'
                  END AS kw,
                  COUNT(*) AS c
                FROM news_items
                GROUP BY kw
                """
            )
        }
        ranking_heat = {
            r["title"]: r["heat"]
            for r in conn.execute(
                """
                SELECT title, (21 - MIN(rank)) AS heat
                FROM rankings
                WHERE platform='taptap' AND category='hot'
                GROUP BY title
                """
            )
        }

        predictions = []
        for g in genres:
            genre = g["genre"]
            score = g["game_count"] * 12
            score += (g["avg_score"] or 7) * 4
            score += news_boost.get(genre, 0) * 8
            if genre in ("射击", "战术"):
                score += ranking_heat.get("三角洲行动", 0) * 1.5
            if genre in ("二次元", "角色扮演"):
                score += 10
            if genre in ("开放世界", "动作角色扮演"):
                score += 8
            reason_parts = [f"收录 {g['game_count']} 款相关游戏"]
            if g["avg_score"]:
                reason_parts.append(f"均分 {g['avg_score']}")
            if news_boost.get(genre):
                reason_parts.append(f"近期资讯命中 {news_boost[genre]} 条")
            predictions.append(
                {
                    "genre": genre,
                    "score": round(score, 1),
                    "game_count": g["game_count"],
                    "avg_score": g["avg_score"],
                    "reason": "；".join(reason_parts),
                }
            )

        predictions.sort(key=lambda x: x["score"], reverse=True)
        rising = [p for p in predictions if p["genre"] != "其他"][:8]
        return {
            "predictions": rising,
            "note": "基于标签覆盖、评分与近期资讯的启发式趋势分，仅供演示参考",
        }
    finally:
        conn.close()


@app.get("/api/compare")
def compare(title: str = Query(..., min_length=1)):
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT g.id, g.title, g.platform, g.platform_id, g.store_url, g.developer,
                   ps.price, ps.original_price, ps.discount_pct, ps.currency, ps.is_free,
                   r.score, r.review_label
            FROM games g
            LEFT JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            LEFT JOIN ratings r ON r.id = (
                SELECT id FROM ratings WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE g.title LIKE ? COLLATE NOCASE
            ORDER BY g.platform, g.title
            """,
            (f"%{title}%",),
        ).fetchall()
        results = [_row(r) for r in rows]
        paid = [r for r in results if r.get("price") is not None and not r.get("is_free")]
        cheapest = min(paid, key=lambda r: r["price"]) if paid else None
        return {
            "query": title,
            "match_count": len(results),
            "results": results,
            "cheapest": cheapest,
        }
    finally:
        conn.close()


@app.get("/api/rankings/meta")
def rankings_meta():
    """Available ranking platforms/categories and latest snapshot hints."""
    conn = connect()
    try:
        snapshots = snapshot_counts(conn)
        platforms = []
        for platform in RANKING_PLATFORMS:
            categories = []
            for cat in RANKING_CATEGORIES.get(platform, []):
                key = f"{platform}:{cat['id']}"
                snap = snapshots.get(key)
                categories.append(
                    {
                        **cat,
                        "has_data": snap is not None,
                        "snapshot_at": snap["snapshot_at"] if snap else None,
                        "count": snap["count"] if snap else 0,
                    }
                )
            platforms.append(
                {
                    "platform": platform,
                    "label": PLATFORM_LABELS.get(platform, platform),
                    "categories": categories,
                    "has_data": any(c["has_data"] for c in categories),
                }
            )
        return {"platforms": platforms}
    finally:
        conn.close()


@app.get("/api/rankings")
def rankings(
    category: str = Query("hot"),
    platform: str = Query("steam"),
    limit: int = Query(20, ge=1, le=100),
):
    if platform not in RANKING_PLATFORMS:
        raise HTTPException(status_code=400, detail=f"未知平台: {platform}")
    valid_cats = {c["id"] for c in RANKING_CATEGORIES.get(platform, [])}
    if valid_cats and category not in valid_cats:
        category = default_category(platform)
    conn = connect()
    try:
        snapshot_at, rows = fetch_rankings(conn, platform, category, limit)
        if not snapshot_at:
            return {"category": category, "platform": platform, "snapshot_at": None, "rankings": []}
        return {
            "category": category,
            "platform": platform,
            "snapshot_at": snapshot_at,
            "rankings": rows,
        }
    finally:
        conn.close()


@app.get("/api/platforms/stats")
def platform_stats():
    return get_or_build("platforms:stats", _platform_stats_impl)


def _platform_stats_impl():
    conn = connect()
    try:
        stats = []
        for platform in PLATFORMS:
            game_count = conn.execute(
                "SELECT COUNT(*) AS c FROM games WHERE lower(trim(platform))=?",
                (platform,),
            ).fetchone()["c"]
            avg_score = conn.execute(
                """
                SELECT ROUND(AVG(r.score), 2) AS avg_score
                FROM games g
                JOIN ratings r ON r.id = (
                    SELECT id FROM ratings WHERE game_id=g.id
                    ORDER BY captured_at DESC LIMIT 1
                )
                WHERE lower(trim(g.platform))=?
                """,
                (platform,),
            ).fetchone()["avg_score"]
            free_count = conn.execute(
                """
                SELECT COUNT(*) AS c FROM games g
                JOIN price_snapshots ps ON ps.id = (
                    SELECT id FROM price_snapshots WHERE game_id=g.id
                    ORDER BY captured_at DESC LIMIT 1
                )
                WHERE lower(trim(g.platform))=? AND ps.is_free=1
                """,
                (platform,),
            ).fetchone()["c"]
            news_count = conn.execute(
                "SELECT COUNT(*) AS c FROM news_items WHERE lower(trim(platform))=?",
                (platform,),
            ).fetchone()["c"]
            avg_price = conn.execute(
                """
                SELECT ROUND(AVG(ps.price), 1) AS avg_price
                FROM games g
                JOIN price_snapshots ps ON ps.id = (
                    SELECT id FROM price_snapshots WHERE game_id=g.id
                    ORDER BY captured_at DESC LIMIT 1
                )
                WHERE lower(trim(g.platform))=? AND ps.is_free=0 AND ps.price IS NOT NULL
                """,
                (platform,),
            ).fetchone()["avg_price"]
            stats.append(
                {
                    "platform": platform,
                    "label": PLATFORM_LABELS[platform],
                    "game_count": game_count,
                    "avg_score": avg_score,
                    "free_count": free_count,
                    "news_count": news_count,
                    "avg_price": avg_price,
                }
            )

        # 7-day price series for paid multi-platform titles
        price_series = [
            _row(r)
            for r in conn.execute(
                """
                SELECT g.title, g.platform, date(ps.captured_at) AS day, ps.price
                FROM games g
                JOIN price_snapshots ps ON ps.game_id = g.id
                WHERE g.title IN (
                    SELECT title FROM games GROUP BY title HAVING COUNT(DISTINCT platform) > 1
                )
                AND ps.is_free = 0
                ORDER BY g.title, g.platform, ps.captured_at
                """
            )
        ]
        return {"platforms": stats, "cross_price_series": price_series}
    finally:
        conn.close()


@app.get("/api/price-movers")
def price_movers(limit: int = Query(10, ge=1, le=50)):
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT g.id, g.title, g.platform,
                   MIN(ps.price) AS min_price,
                   MAX(ps.price) AS max_price,
                   ROUND(MAX(ps.price) - MIN(ps.price), 1) AS delta
            FROM games g
            JOIN price_snapshots ps ON ps.game_id = g.id
            WHERE ps.is_free = 0
            GROUP BY g.id
            HAVING COUNT(ps.id) > 1 AND delta > 0
            ORDER BY delta DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return {"movers": [_row(r) for r in rows]}
    finally:
        conn.close()


# —— 类型实验室 / 玩法组合 ——


@app.get("/api/tags/overview")
def tags_overview(tag_type: str | None = None, limit: int = Query(80, ge=1, le=200)):
    """Normalized tag list with counts for Type Lab."""
    return get_or_build(
        f"tags:overview:{tag_type}:{limit}",
        lambda: _with_conn(combo_svc.tags_overview, tag_type=tag_type, limit=limit),
    )


@app.get("/api/tags/{tag}/insight")
def tag_insight(tag: str):
    """Single tag / genre insight: games, platforms, scores, news, heat."""
    conn = connect()
    try:
        return combo_svc.tag_insight(conn, tag)
    finally:
        conn.close()


@app.get("/api/combos")
def combos_list(
    min_count: int = Query(1, ge=1, le=50),
    limit: int = Query(40, ge=1, le=100),
):
    """Co-occurrence combo ranking (e.g. MMO + RPG)."""
    return get_or_build(
        f"combos:list:{min_count}:{limit}",
        lambda: _with_conn(combo_svc.list_combos, min_count=min_count, limit=limit),
    )


@app.get("/api/combos/query")
def combos_query(
    tags: str = Query(..., description="逗号分隔，至少 2 个，如 MMO,RPG"),
):
    """Query a specific multi-tag combination."""
    parts = [p.strip() for p in tags.split(",") if p.strip()]
    if len(parts) < 2:
        raise HTTPException(status_code=400, detail="请提供至少 2 个标签，例如 tags=MMO,RPG")
    conn = connect()
    try:
        return combo_svc.query_combo(conn, parts)
    finally:
        conn.close()


@app.get("/api/combos/multi")
def combos_multi_list(
    size: int = Query(3, ge=3, le=4, description="组合大小：3 或 4"),
    min_count: int = Query(1, ge=1, le=50),
    limit: int = Query(20, ge=1, le=100),
):
    """3+ tag co-occurrence ranking."""
    return get_or_build(
        f"combos:multi:{size}:{min_count}:{limit}",
        lambda: _with_conn(
            combo_svc.list_multi_combos, size=size, min_count=min_count, limit=limit
        ),
    )


@app.get("/api/combos/multi/query")
def combos_multi_query(
    tags: str = Query(..., description="逗号分隔，至少 3 个，如 Action,RPG,Roguelike"),
):
    """Query a specific 3+ tag combination."""
    parts = [p.strip() for p in tags.split(",") if p.strip()]
    if len(parts) < 3:
        raise HTTPException(
            status_code=400,
            detail="请提供至少 3 个标签，例如 tags=Action,RPG,Roguelike",
        )
    conn = connect()
    try:
        return combo_svc.query_multi_combo(conn, parts)
    finally:
        conn.close()


@app.get("/api/combos/opportunities")
def combos_opportunities(
    limit: int = Query(20, ge=1, le=50),
    min_single: int = Query(2, ge=1, le=20),
):
    """Scarce high-potential combos (hot singles, low co-occurrence)."""
    return get_or_build(
        f"combos:opps:{limit}:{min_single}",
        lambda: _with_conn(combo_svc.opportunities, limit=limit, min_single=min_single),
    )


@app.get("/api/combos/ideas")
def combos_ideas_list():
    conn = connect()
    try:
        return combo_svc.list_ideas(conn)
    finally:
        conn.close()


@app.post("/api/combos/ideas")
def combos_ideas_create(body: ComboIdeaCreate):
    conn = connect()
    try:
        return combo_svc.create_idea(
            conn,
            title=body.title or "",
            tags=body.tags,
            rationale=body.rationale,
            source=body.source,
            score_hint=body.score_hint,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@app.delete("/api/combos/ideas/{idea_id}")
def combos_ideas_delete(idea_id: int):
    conn = connect()
    try:
        return combo_svc.delete_idea(conn, idea_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"创意不存在: {idea_id}") from exc
    finally:
        conn.close()


# —— 买量情报 (UA Intelligence) ——


@app.get("/api/ua/platforms")
def ua_platforms():
    """买量平台目录（规则配置，非 spend 数据）。"""
    return ua_svc.get_platforms()


@app.get("/api/ua/trends")
def ua_trends():
    """买量趋势方向性文案 + 资讯计数。"""
    return ua_svc.get_trends()


@app.get("/api/ua/recommendations")
def ua_recommendations(tags: str | None = Query(None, description="逗号分隔品类标签，如 RPG,MMO")):
    """品类→渠道推荐（规则匹配）。"""
    parts = [t.strip() for t in (tags or "").split(",") if t.strip()]
    return ua_svc.get_recommendations(parts or None)


@app.get("/api/ua/news")
def ua_news(limit: int = Query(30, ge=1, le=100)):
    """买量相关资讯（RSS 爬取，platform=ua）。"""
    return ua_svc.get_ua_news(limit=limit)


@app.post("/api/ua/refresh")
def ua_refresh(wait: bool = Query(False, description="true=同步等待完成")):
    """手动触发买量资讯 RSS 更新。"""
    try:
        job = ua_news_service.start_refresh(wait=wait, trigger="manual")
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "job": {
            "id": job.id,
            "status": job.status,
            "started_at": job.started_at,
            "finished_at": job.finished_at,
            "error": job.error,
            "results": job.results,
            "trigger": job.trigger,
        },
        "async": not wait,
        "status_url": "/api/ua/status",
    }


@app.get("/api/ua/status")
def ua_status():
    """买量资讯上次/下次更新时间。"""
    return ua_news_service.get_status()


@app.get("/api/industry/meta")
def industry_meta():
    """行业情报源与分类说明。"""
    return industry_svc.get_meta()


@app.get("/api/industry/news")
def industry_news(
    category: str | None = Query(None, description="producer|direction|company|general|all"),
    q: str | None = Query(None, max_length=120),
    days: int = Query(30, ge=1, le=180),
    limit: int = Query(50, ge=1, le=200),
    lang: str = Query("both", description="en|zh|both — 显示语言偏好"),
):
    """制作人动向 / 玩法方向 / 公司战略 — 分类资讯流。"""
    return industry_svc.get_news(category=category, q=q, days=days, limit=limit, lang=lang)


@app.get("/api/industry/pulse")
def industry_pulse(days: int = Query(14, ge=1, le=90)):
    """行业脉搏：各分类热点 + 标题关键词。"""
    return industry_svc.get_pulse(days=days)


@app.get("/api/industry/companies")
def industry_companies(limit: int = Query(30, ge=1, le=100)):
    """全球游戏公司动向雷达。"""
    return industry_svc.get_company_radar(limit=limit)


@app.post("/api/industry/refresh")
def industry_refresh(wait: bool = Query(False, description="true=同步等待完成")):
    """拉取全球行业 RSS + Steam 官方新闻 + Reddit 讨论。"""
    try:
        job = industry_intel_service.start_refresh(wait=wait, trigger="manual")
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "job": asdict(job),
        "async": not wait,
        "status_url": "/api/industry/status",
    }


@app.get("/api/industry/status")
def industry_status():
    return industry_intel_service.get_status()


@app.get("/api/industry/digest")
def industry_digest(
    date: str | None = Query(None, alias="date", description="YYYY-MM-DD"),
    category: str | None = Query(None),
):
    """每日分类摘要（近24h rollup）。"""
    return get_digest(digest_date=date, category=category)


@app.get("/api/industry/analysis")
def industry_analysis(days: int = Query(7, ge=1, le=90)):
    """周报式汇总：分类计数 + 可选 LLM 简析。"""
    return get_weekly_analysis(days=days)


@app.post("/api/industry/enrich")
def industry_enrich(
    wait: bool = Query(False, description="true=同步等待完成"),
    limit: int | None = Query(None, ge=1, le=200),
    retry_failed: bool = Query(False, description="仅重试 failed 条目"),
    process_all: bool = Query(False, description="循环处理直到无 pending"),
):
    """触发翻译/分析 enrichment（幂等，跳过已完成条目）。"""
    try:
        job = industry_enrich_service.start_enrich(
            wait=wait,
            limit=limit,
            retry_failed=retry_failed,
            process_all=process_all,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "job": asdict(job),
        "async": not wait,
        "status_url": "/api/industry/enrich/status",
    }


@app.get("/api/industry/enrich/status")
def industry_enrich_status():
    return industry_enrich_service.get_status()


@app.post("/api/industry/digest/build")
def industry_digest_build(
    date: str | None = Query(None, alias="date"),
    category: str | None = Query(None),
):
    """手动重建每日摘要。"""
    return build_daily_digest(digest_date=date, category=category)


def main():
    import uvicorn

    cfg = settings()
    uvicorn.run(
        "api.main:app",
        host=cfg["host"],
        port=cfg["port"],
        reload=cfg["reload"],
        workers=1 if cfg["reload"] else cfg["workers"],
        log_level=os.environ.get("LOG_LEVEL", "info").lower(),
    )


if __name__ == "__main__":
    main()
