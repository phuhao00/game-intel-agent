"""Industry intel refresh scheduler."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from api.db import ROOT, db_path

logger = logging.getLogger(__name__)
STATUS_PATH = ROOT / "data" / "industry_intel_status.json"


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


@dataclass
class IndustryIntelJob:
    id: str
    status: str = "queued"
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    results: dict[str, Any] = field(default_factory=dict)
    trigger: str = "manual"


class IndustryIntelService:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._enabled = _env_bool(
            "INDUSTRY_INTEL_SCHEDULE_ENABLED",
            os.environ.get("APP_ENV", "").strip().lower() != "production",
        )
        self._interval_hours = _env_int("INDUSTRY_INTEL_INTERVAL_HOURS", 4, minimum=1)
        self._current: IndustryIntelJob | None = None
        self._last: IndustryIntelJob | None = None
        self._last_success_at: datetime | None = None
        self._next_run_at: datetime | None = None
        self._scheduler = None
        self._load_persisted()

    def _load_persisted(self) -> None:
        if not STATUS_PATH.exists():
            return
        try:
            raw = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
            self._last_success_at = _parse_iso(raw.get("last_success_at"))
            last = raw.get("last_job")
            if isinstance(last, dict) and last.get("id"):
                self._last = IndustryIntelJob(**{k: last[k] for k in IndustryIntelJob.__dataclass_fields__ if k in last})
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            logger.warning("industry status load failed: %s", exc)

    def _persist(self) -> None:
        STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATUS_PATH.write_text(
            json.dumps(
                {
                    "last_success_at": _iso(self._last_success_at),
                    "last_job": asdict(self._last) if self._last else None,
                    "current_job": asdict(self._current) if self._current else None,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "schedule_enabled": self._enabled,
                "interval_hours": self._interval_hours,
                "last_success_at": _iso(self._last_success_at),
                "next_run_at": _iso(self._next_run_at),
                "busy": self._current is not None,
                "last_job": asdict(self._last) if self._last else None,
                "current_job": asdict(self._current) if self._current else None,
            }

    def start_scheduler(self) -> None:
        if not self._enabled:
            logger.info("industry intel scheduler disabled")
            return
        try:
            from apscheduler.schedulers.background import BackgroundScheduler
        except ImportError:
            logger.warning("apscheduler not available for industry intel")
            return

        if self._scheduler is not None:
            return
        self._scheduler = BackgroundScheduler(timezone="UTC")
        self._scheduler.add_job(
            self._scheduled_trigger,
            "interval",
            hours=self._interval_hours,
            id="industry_intel_refresh",
            replace_existing=True,
        )
        self._scheduler.start()
        self._next_run_at = _utc_now() + timedelta(hours=self._interval_hours)
        logger.info(
            "industry intel scheduler started enabled=%s interval=%sh",
            self._enabled,
            self._interval_hours,
        )

    def stop_scheduler(self) -> None:
        if self._scheduler:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None

    def _scheduled_trigger(self) -> None:
        try:
            self.start_refresh(wait=False, trigger="schedule")
        except RuntimeError as exc:
            logger.warning("scheduled industry refresh skipped: %s", exc)

    def start_refresh(self, *, wait: bool = False, trigger: str = "manual") -> IndustryIntelJob:
        with self._lock:
            if self._current is not None:
                raise RuntimeError("行业情报爬取进行中，请稍后再试")
            job = IndustryIntelJob(id=uuid.uuid4().hex[:12], trigger=trigger)
            self._current = job

        def _run() -> None:
            job.started_at = _iso(_utc_now())
            job.status = "running"
            try:
                result = self._run_spider()
                job.results = result
                job.status = "success" if result.get("ok") else "failed"
                job.error = result.get("error")
                if job.status == "success":
                    with self._lock:
                        self._last_success_at = _utc_now()
                        if self._enabled:
                            self._next_run_at = _utc_now() + timedelta(hours=self._interval_hours)
                    if _env_bool("INDUSTRY_ENRICH_ENABLED", True):
                        try:
                            from api.industry_enrich import industry_enrich_service

                            industry_enrich_service.start_enrich(
                                wait=False,
                                trigger="post_refresh",
                            )
                        except RuntimeError as exc:
                            logger.info("post-refresh enrich skipped: %s", exc)
            except Exception as exc:  # noqa: BLE001
                logger.exception("industry intel job failed")
                job.status = "failed"
                job.error = str(exc)
            finally:
                job.finished_at = _iso(_utc_now())
                with self._lock:
                    self._last = job
                    self._current = None
                    self._persist()

        thread = threading.Thread(target=_run, name="industry-intel", daemon=True)
        thread.start()
        if wait:
            thread.join()
        return job

    def _run_spider(self) -> dict[str, Any]:
        steam_limit = os.environ.get("INDUSTRY_STEAM_NEWS_LIMIT", "30")
        cmd = [
            sys.executable,
            "-m",
            "scrapy",
            "crawl",
            "industry_intel",
            "-a",
            f"steam_news_limit={steam_limit}",
            "-s",
            f"GAME_INTEL_DB={db_path()}",
        ]
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=int(os.environ.get("INDUSTRY_INTEL_TIMEOUT_SECONDS", "300")),
        )
        tail = (proc.stdout or "")[-2000:] + (proc.stderr or "")[-2000:]
        ok = proc.returncode == 0
        return {
            "ok": ok,
            "returncode": proc.returncode,
            "log_tail": tail[-1500:],
            "error": None if ok else f"scrapy exit {proc.returncode}",
        }


industry_intel_service = IndustryIntelService()
