"""Crawl job runner + optional interval scheduler for Scrapy spiders."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from api.db import ROOT, connect, db_path
from api.platforms import PLATFORMS

logger = logging.getLogger(__name__)

STATUS_PATH = ROOT / "data" / "crawl_status.json"
CONFIG_PATH = ROOT / "data" / "crawl_config.json"

# Default spider CLI args — richer real pull for dashboard「立即更新」
SPIDER_ARGS: dict[str, list[str]] = {
    "steam": [
        "-a",
        "mode=featured",
        "-a",
        "max_apps=100",
        "-a",
        "genre_terms=rpg,action,indie,strategy,adventure,simulation,horror,roguelike,shooter,survival,puzzle,racing,sports,metroidvania,co-op,card",
        "-a",
        "app_ids=730,570,440,1245620,2358720,1091500,814380,1174180,1086940,892970,1145360,646570,1794680,2379780,1092790,548430,413150,105600,252950,271590",
    ],
    "epic": ["-a", "mode=free_and_search", "-a", "count=80"],
    "taptap": [
        "-a",
        "mode=pages",
        "-a",
        "category=all",
        "-a",
        "limit=60",
        "-a",
        "fetch_details=1",
    ],
    "gog": [
        "-a",
        "mode=catalog",
        "-a",
        "limit=48",
        "-a",
        "pages=2",
        "-a",
        "country=CN",
        "-a",
        "currency=CNY",
    ],
    "xbox": [
        "-a",
        "mode=gamepass",
        "-a",
        "limit=80",
        "-a",
        "market=CN",
        "-a",
        "language=zh-CN",
    ],
    "psn": [
        "-a",
        "mode=all",
        "-a",
        "limit=40",
        "-a",
        "fetch_details=1",
        "-a",
        "country=us",
        "-a",
        "lang=en",
    ],
    "itch": ["-a", "mode=all", "-a", "limit=50"],
}

_SCRAPY_STAT_RE = re.compile(r"'([^']+)':\s*(-?\d+(?:\.\d+)?)")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _default_schedule_enabled() -> bool:
    if os.environ.get("APP_ENV", "").strip().lower() == "production":
        return False
    return True


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, *, minimum: int = 1) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _count_platform_games(platform: str) -> int:
    conn = connect()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM games WHERE platform=?",
            (platform,),
        ).fetchone()
        return int(row["c"])
    finally:
        conn.close()


def _parse_scrapy_stats(output: str) -> dict[str, float]:
    stats: dict[str, float] = {}
    for key, raw in _SCRAPY_STAT_RE.findall(output):
        try:
            stats[key] = float(raw)
        except ValueError:
            continue
    return stats


def _spider_result_ok(
    platform: str,
    *,
    returncode: int,
    stats: dict[str, float],
    games_before: int,
    games_after: int,
    log_tail: str,
) -> tuple[bool, str | None]:
    if returncode != 0:
        return False, f"scrapy 退出码 {returncode}"

    items = int(stats.get("item_scraped_count", 0))
    exceptions = int(stats.get("downloader/exception_count", 0))
    delta = max(0, games_after - games_before)

    if items > 0 or delta > 0:
        return True, None

    if exceptions > 0:
        if "itch.io" in log_tail or platform == "itch":
            return (
                False,
                "itch.io 网络不可达（TCP 超时）。请设置 HTTPS_PROXY/HTTP_PROXY 或 ITCH_FEED_BASE 后重试",
            )
        return False, f"下载失败 {exceptions} 次，未入库任何条目"

    if platform == "itch":
        return (
            False,
            "itch.io 未返回数据（常见原因：国内网络无法直连 itch.io RSS；可设 HTTPS_PROXY）",
        )

    return False, "爬虫完成但未抓取到任何条目（请检查参数或平台 API 是否变更）"


@dataclass
class CrawlConfig:
    enabled: bool = True
    interval_minutes: int = 360
    max_concurrency: int = 3


@dataclass
class CrawlJob:
    id: str
    platforms: list[str]
    status: str = "queued"  # queued | running | success | failed
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    results: dict[str, Any] = field(default_factory=dict)
    trigger: str = "manual"  # manual | schedule
    max_concurrency: int | None = None


class CrawlService:
    """Thread-safe crawl orchestrator shared by API + scheduler."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._config = self._load_config()
        self._current: CrawlJob | None = None
        self._last: CrawlJob | None = None
        self._last_success_at: datetime | None = None
        self._next_run_at: datetime | None = None
        self._scheduler = None
        self._load_persisted_status()

    def _load_config(self) -> CrawlConfig:
        cfg = CrawlConfig(
            enabled=_env_bool("CRAWL_SCHEDULE_ENABLED", _default_schedule_enabled()),
            interval_minutes=_env_int("CRAWL_INTERVAL_MINUTES", 360, minimum=5),
            max_concurrency=_env_int("CRAWL_MAX_CONCURRENCY", 3, minimum=1),
        )
        if CONFIG_PATH.exists():
            try:
                raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                if "enabled" in raw:
                    cfg.enabled = bool(raw["enabled"])
                if "interval_minutes" in raw:
                    cfg.interval_minutes = max(5, int(raw["interval_minutes"]))
                if "max_concurrency" in raw:
                    cfg.max_concurrency = max(1, min(8, int(raw["max_concurrency"])))
            except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
                logger.warning("failed to load crawl config: %s", exc)
        cfg.max_concurrency = max(1, min(8, cfg.max_concurrency))
        return cfg

    def _save_config(self) -> None:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(
            json.dumps(asdict(self._config), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _load_persisted_status(self) -> None:
        if not STATUS_PATH.exists():
            return
        try:
            raw = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
            self._last_success_at = _parse_iso(raw.get("last_success_at"))
            last = raw.get("last_job")
            if isinstance(last, dict) and last.get("id"):
                self._last = CrawlJob(
                    id=last["id"],
                    platforms=list(last.get("platforms") or []),
                    status=last.get("status") or "failed",
                    started_at=last.get("started_at"),
                    finished_at=last.get("finished_at"),
                    error=last.get("error"),
                    results=dict(last.get("results") or {}),
                    trigger=last.get("trigger") or "manual",
                    max_concurrency=last.get("max_concurrency"),
                )
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            logger.warning("failed to load crawl status: %s", exc)

    def _persist_status(self) -> None:
        STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "last_success_at": _iso(self._last_success_at),
            "last_job": asdict(self._last) if self._last else None,
            "current_job": asdict(self._current) if self._current else None,
        }
        STATUS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            current = asdict(self._current) if self._current else None
            last = asdict(self._last) if self._last else None
            has_itch_proxy = bool(
                os.environ.get("HTTPS_PROXY")
                or os.environ.get("HTTP_PROXY")
                or os.environ.get("ALL_PROXY")
                or os.environ.get("ITCH_FEED_BASE")
            )
            itch_hint = None
            if not has_itch_proxy:
                itch_hint = (
                    "未检测到 HTTPS_PROXY / HTTP_PROXY / ITCH_FEED_BASE："
                    "国内直连 itch.io RSS 常超时，侧栏「立即更新」后 itch 失败属预期"
                )
            return {
                "db_path": str(db_path()),
                "schedule_enabled": self._config.enabled,
                "interval_minutes": self._config.interval_minutes,
                "max_concurrency": self._config.max_concurrency,
                "last_success_at": _iso(self._last_success_at),
                "next_run_at": _iso(self._next_run_at),
                "current_job": current,
                "last_job": last,
                "busy": self._current is not None
                and self._current.status in {"queued", "running"},
                "itch_proxy_configured": has_itch_proxy,
                "itch_proxy_hint": itch_hint,
            }

    def update_schedule(
        self,
        *,
        enabled: bool | None = None,
        interval_minutes: int | None = None,
        max_concurrency: int | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if enabled is not None:
                self._config.enabled = bool(enabled)
            if interval_minutes is not None:
                self._config.interval_minutes = max(5, int(interval_minutes))
            if max_concurrency is not None:
                self._config.max_concurrency = max(1, min(8, int(max_concurrency)))
            self._save_config()
            self._reschedule_locked()
            return self.get_status()

    def start_scheduler(self) -> None:
        try:
            from apscheduler.schedulers.background import BackgroundScheduler
        except ImportError:
            logger.warning("apscheduler not installed; scheduled crawl disabled")
            return

        with self._lock:
            if self._scheduler is not None:
                return
            self._scheduler = BackgroundScheduler(timezone="UTC")
            self._scheduler.start()
            self._reschedule_locked()
            logger.info(
                "crawl scheduler started enabled=%s interval=%sm concurrency=%s",
                self._config.enabled,
                self._config.interval_minutes,
                self._config.max_concurrency,
            )

    def stop_scheduler(self) -> None:
        with self._lock:
            if self._scheduler is None:
                return
            self._scheduler.shutdown(wait=False)
            self._scheduler = None
            self._next_run_at = None

    def _reschedule_locked(self) -> None:
        if self._scheduler is None:
            return
        job_id = "game_intel_crawl"
        try:
            self._scheduler.remove_job(job_id)
        except Exception:
            pass
        self._next_run_at = None
        if not self._config.enabled:
            return
        minutes = self._config.interval_minutes
        self._scheduler.add_job(
            self._scheduled_trigger,
            "interval",
            minutes=minutes,
            id=job_id,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            next_run_time=_utc_now() + timedelta(minutes=minutes),
        )
        job = self._scheduler.get_job(job_id)
        if job and job.next_run_time:
            nxt = job.next_run_time
            if nxt.tzinfo is None:
                nxt = nxt.replace(tzinfo=timezone.utc)
            self._next_run_at = nxt

    def _scheduled_trigger(self) -> None:
        try:
            self.start_crawl(platforms=None, wait=False, trigger="schedule")
        except RuntimeError as exc:
            logger.info("scheduled crawl skipped: %s", exc)
        with self._lock:
            self._reschedule_locked()

    def start_crawl(
        self,
        platforms: list[str] | None = None,
        *,
        wait: bool = False,
        trigger: str = "manual",
    ) -> CrawlJob:
        selected = self._normalize_platforms(platforms)
        with self._lock:
            if self._current is not None and self._current.status in {"queued", "running"}:
                raise RuntimeError("已有爬虫任务在运行，请稍后再试")
            job = CrawlJob(
                id=uuid.uuid4().hex[:12],
                platforms=selected,
                status="queued",
                trigger=trigger,
                max_concurrency=self._config.max_concurrency,
                results={
                    p: {"status": "queued", "ok": None} for p in selected
                },
            )
            self._current = job

        if wait:
            self._run_job(job)
            return job

        thread = threading.Thread(
            target=self._run_job,
            args=(job,),
            name=f"crawl-{job.id}",
            daemon=True,
        )
        thread.start()
        return job

    def _normalize_platforms(self, platforms: list[str] | None) -> list[str]:
        if not platforms:
            return list(PLATFORMS)
        out: list[str] = []
        for p in platforms:
            name = p.strip().lower()
            if name not in PLATFORMS:
                raise ValueError(f"未知平台: {p}，可选: {', '.join(PLATFORMS)}")
            if name not in out:
                out.append(name)
        return out

    def _set_platform_result(self, job: CrawlJob, platform: str, result: dict[str, Any]) -> None:
        with self._lock:
            job.results[platform] = result
            if self._current and self._current.id == job.id:
                self._persist_status()

    def _run_job(self, job: CrawlJob) -> None:
        with self._lock:
            job.status = "running"
            job.started_at = _iso(_utc_now())
            self._persist_status()

        use_mock = _env_bool("CRAWL_USE_MOCK", False)
        workers = max(1, min(8, job.max_concurrency or self._config.max_concurrency or 3))
        errors: list[str] = []
        wall_start = _utc_now()

        def _one(platform: str) -> tuple[str, dict[str, Any]]:
            self._set_platform_result(
                job,
                platform,
                {"status": "running", "ok": None, "started_at": _iso(_utc_now())},
            )
            retries = max(0, _env_int("CRAWL_PLATFORM_RETRIES", 1, minimum=0))
            # itch without proxy almost always fails — don't burn a full retry cycle
            if platform == "itch" and not (
                os.environ.get("HTTPS_PROXY")
                or os.environ.get("HTTP_PROXY")
                or os.environ.get("ALL_PROXY")
                or os.environ.get("ITCH_FEED_BASE")
            ):
                retries = 0
            attempt = 0
            last_result: dict[str, Any] = {}
            while attempt <= retries:
                attempt += 1
                if attempt > 1:
                    time.sleep(min(8.0, 1.5 * attempt))
                    self._set_platform_result(
                        job,
                        platform,
                        {
                            "status": "running",
                            "ok": None,
                            "retry": attempt,
                            "started_at": _iso(_utc_now()),
                        },
                    )
                    logger.info("retrying spider %s (attempt %s/%s)", platform, attempt, retries + 1)
                try:
                    if use_mock:
                        result = self._run_mock(platform)
                    else:
                        result = self._run_spider(platform)
                    result.setdefault("status", "done" if result.get("ok") else "failed")
                    result.setdefault("finished_at", _iso(_utc_now()))
                    if attempt > 1:
                        result["retries"] = attempt - 1
                    last_result = result
                    if result.get("ok"):
                        return platform, result
                except Exception as exc:  # noqa: BLE001
                    logger.exception("spider %s failed (attempt %s)", platform, attempt)
                    last_result = {
                        "ok": False,
                        "status": "failed",
                        "error": str(exc),
                        "finished_at": _iso(_utc_now()),
                        "retries": attempt - 1,
                    }
            return platform, last_result

        try:
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="crawl") as pool:
                futures = {pool.submit(_one, p): p for p in job.platforms}
                for fut in as_completed(futures):
                    platform, result = fut.result()
                    self._set_platform_result(job, platform, result)
                    if result.get("ok") is False:
                        errors.append(f"{platform}: {result.get('error')}")

            wall_seconds = (_utc_now() - wall_start).total_seconds()
            with self._lock:
                job.results["_meta"] = {
                    "wall_seconds": round(wall_seconds, 1),
                    "max_concurrency": workers,
                    "parallel": workers > 1 and len(job.platforms) > 1,
                }
                job.finished_at = _iso(_utc_now())
                if errors and len(errors) == len(job.platforms):
                    job.status = "failed"
                    job.error = "; ".join(errors)
                elif errors:
                    job.status = "degraded"
                    job.error = "部分平台失败: " + "; ".join(errors)
                else:
                    job.status = "success"
                    job.error = None
                if job.status in {"success", "degraded"}:
                    self._last_success_at = _utc_now()
                self._last = job
                self._current = None
                self._persist_status()
            if job.status in {"success", "degraded"}:
                # 新数据落库 → 聚合缓存失效并后台预热，看板刷新即拿到新结果
                from api.cache import invalidate, warm_caches_async

                invalidate()
                warm_caches_async()
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                job.status = "failed"
                job.error = str(exc)
                job.finished_at = _iso(_utc_now())
                self._last = job
                self._current = None
                self._persist_status()
            logger.exception("crawl job %s crashed", job.id)

    def _run_spider(self, platform: str) -> dict[str, Any]:
        database = str(db_path().resolve())
        games_before = _count_platform_games(platform)
        cmd = [
            sys.executable,
            "-m",
            "scrapy",
            "crawl",
            platform,
            "-s",
            f"DATABASE_PATH={database}",
            "-s",
            "LOG_LEVEL=INFO",
            *SPIDER_ARGS.get(platform, []),
        ]
        # Per-platform delay overrides (keep DOWNLOAD_DELAY, avoid 429)
        delay_env = {
            "steam": "STEAM_DOWNLOAD_DELAY",
            "epic": "EPIC_DOWNLOAD_DELAY",
            "gog": "GOG_DOWNLOAD_DELAY",
            "xbox": "XBOX_DOWNLOAD_DELAY",
            "psn": "PSN_DOWNLOAD_DELAY",
            "itch": "ITCH_DOWNLOAD_DELAY",
            "taptap": "TAPTAP_DOWNLOAD_DELAY",
        }.get(platform)
        if delay_env and os.environ.get(delay_env):
            cmd.extend(["-s", f"DOWNLOAD_DELAY={os.environ[delay_env]}"])

        env = os.environ.copy()
        env["GAME_INTEL_DB"] = database
        logger.info("running crawl: %s", " ".join(cmd))
        try:
            completed = subprocess.run(
                cmd,
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=int(os.environ.get("CRAWL_TIMEOUT_SECONDS", "900")),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            return {
                "ok": False,
                "status": "failed",
                "error": f"超时（{exc.timeout}s）",
                "returncode": -1,
                "games_before": games_before,
                "games_after": games_before,
            }
        except FileNotFoundError:
            return {
                "ok": False,
                "status": "failed",
                "error": "未找到 scrapy / Python，请先 pip install -r requirements.txt",
                "returncode": -1,
                "games_before": games_before,
                "games_after": games_before,
            }

        combined = (completed.stdout or "") + "\n" + (completed.stderr or "")
        tail = combined.strip()[-2000:]
        stats = _parse_scrapy_stats(combined)
        games_after = _count_platform_games(platform)
        ok, error = _spider_result_ok(
            platform,
            returncode=completed.returncode,
            stats=stats,
            games_before=games_before,
            games_after=games_after,
            log_tail=tail,
        )
        result: dict[str, Any] = {
            "ok": ok,
            "status": "done" if ok else "failed",
            "returncode": completed.returncode,
            "log_tail": tail[-500:] if tail else "",
            "games_before": games_before,
            "games_after": games_after,
            "games_added": max(0, games_after - games_before),
            "items_scraped": int(stats.get("item_scraped_count", 0)),
            "download_errors": int(stats.get("downloader/exception_count", 0)),
        }
        if error:
            result["error"] = error
            if not ok and completed.returncode != 0 and tail:
                result["error"] += f": {tail[-400:]}"
        return result

    def _run_mock(self, platform: str) -> dict[str, Any]:
        """Dev-only offline path: upsert a tiny marker row."""
        from api.db import connect, init_schema

        conn = connect()
        try:
            init_schema(conn)
            now = _iso(_utc_now())
            pid = f"mock-{platform}"
            conn.execute(
                """
                INSERT INTO games (title, platform, platform_id, description, store_url, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(platform, platform_id) DO UPDATE SET
                    title=excluded.title,
                    description=excluded.description,
                    updated_at=excluded.updated_at
                """,
                (
                    f"[MOCK] {platform.upper()} refresh",
                    platform,
                    pid,
                    f"开发开关 CRAWL_USE_MOCK 写入，时间 {now}",
                    f"https://example.com/{platform}/mock",
                    now,
                ),
            )
            conn.commit()
            return {"ok": True, "mock": True, "platform": platform, "status": "done"}
        finally:
            conn.close()


crawl_service = CrawlService()
