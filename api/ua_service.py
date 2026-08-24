"""UA news refresh scheduler — runs ua_news Scrapy spider on interval."""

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

STATUS_PATH = ROOT / "data" / "ua_news_status.json"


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
class UaNewsJob:
    id: str
    status: str = "queued"  # queued | running | success | failed
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    results: dict[str, Any] = field(default_factory=dict)
    trigger: str = "manual"  # manual | schedule


class UaNewsService:
    """Thread-safe UA news refresh orchestrator."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._enabled = _env_bool("UA_NEWS_SCHEDULE_ENABLED", True)
        self._interval_hours = _env_int("UA_NEWS_INTERVAL_HOURS", 6, minimum=1)
        self._current: UaNewsJob | None = None
        self._last: UaNewsJob | None = None
        self._last_success_at: datetime | None = None
        self._next_run_at: datetime | None = None
        self._scheduler = None
        self._load_persisted_status()

    def _load_persisted_status(self) -> None:
        if not STATUS_PATH.exists():
            return
        try:
            raw = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
            self._last_success_at = _parse_iso(raw.get("last_success_at"))
            last = raw.get("last_job")
            if isinstance(last, dict) and last.get("id"):
                self._last = UaNewsJob(
                    id=last["id"],
                    status=last.get("status") or "failed",
                    started_at=last.get("started_at"),
                    finished_at=last.get("finished_at"),
                    error=last.get("error"),
                    results=dict(last.get("results") or {}),
                    trigger=last.get("trigger") or "manual",
                )
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            logger.warning("failed to load ua news status: %s", exc)

    def _persist_status(self) -> None:
        STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "last_success_at": _iso(self._last_success_at),
            "last_job": asdict(self._last) if self._last else None,
        }
        STATUS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "schedule_enabled": self._enabled,
                "interval_hours": self._interval_hours,
                "last_success_at": _iso(self._last_success_at),
                "next_run_at": _iso(self._next_run_at),
                "current_job": asdict(self._current) if self._current else None,
                "last_job": asdict(self._last) if self._last else None,
                "busy": self._current is not None
                and self._current.status in {"queued", "running"},
            }

    def start_scheduler(self) -> None:
        try:
            from apscheduler.schedulers.background import BackgroundScheduler
        except ImportError:
            logger.warning("apscheduler not installed; UA news schedule disabled")
            return

        with self._lock:
            if self._scheduler is not None:
                return
            self._scheduler = BackgroundScheduler(timezone="UTC")
            self._scheduler.start()
            self._reschedule_locked()
            logger.info(
                "ua news scheduler started enabled=%s interval=%sh",
                self._enabled,
                self._interval_hours,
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
        job_id = "ua_news_refresh"
        try:
            self._scheduler.remove_job(job_id)
        except Exception:
            pass
        self._next_run_at = None
        if not self._enabled:
            return
        hours = self._interval_hours
        self._scheduler.add_job(
            self._scheduled_trigger,
            "interval",
            hours=hours,
            id=job_id,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            next_run_time=_utc_now() + timedelta(hours=hours),
        )
        job = self._scheduler.get_job(job_id)
        if job and job.next_run_time:
            nxt = job.next_run_time
            if nxt.tzinfo is None:
                nxt = nxt.replace(tzinfo=timezone.utc)
            self._next_run_at = nxt

    def _scheduled_trigger(self) -> None:
        try:
            self.start_refresh(wait=False, trigger="schedule")
        except RuntimeError as exc:
            logger.info("scheduled ua news refresh skipped: %s", exc)
        with self._lock:
            self._reschedule_locked()

    def start_refresh(self, *, wait: bool = False, trigger: str = "manual") -> UaNewsJob:
        with self._lock:
            if self._current is not None and self._current.status in {"queued", "running"}:
                raise RuntimeError("已有买量资讯更新任务在运行，请稍后再试")
            job = UaNewsJob(id=uuid.uuid4().hex[:12], trigger=trigger)
            self._current = job

        if wait:
            self._run_job(job)
            return job

        thread = threading.Thread(
            target=self._run_job,
            args=(job,),
            name=f"ua-news-{job.id}",
            daemon=True,
        )
        thread.start()
        return job

    def _run_job(self, job: UaNewsJob) -> None:
        with self._lock:
            job.status = "running"
            job.started_at = _iso(_utc_now())

        try:
            result = self._run_spider()
            with self._lock:
                job.results = result
                job.finished_at = _iso(_utc_now())
                if result.get("ok"):
                    job.status = "success"
                    job.error = result.get("warning")
                    self._last_success_at = _utc_now()
                else:
                    job.status = "failed"
                    job.error = result.get("error", "unknown error")
                self._last = job
                self._current = None
                self._persist_status()
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                job.status = "failed"
                job.error = str(exc)
                job.finished_at = _iso(_utc_now())
                self._last = job
                self._current = None
                self._persist_status()
            logger.exception("ua news job %s crashed", job.id)

    def _run_spider(self) -> dict[str, Any]:
        database = str(db_path().resolve())
        cmd = [
            sys.executable,
            "-m",
            "scrapy",
            "crawl",
            "ua_news",
            "-s",
            f"DATABASE_PATH={database}",
            "-s",
            "LOG_LEVEL=INFO",
        ]
        env = os.environ.copy()
        env["GAME_INTEL_DB"] = database
        logger.info("running ua news crawl: %s", " ".join(cmd))
        try:
            completed = subprocess.run(
                cmd,
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=int(os.environ.get("UA_NEWS_TIMEOUT_SECONDS", "300")),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            return {"ok": False, "error": f"超时（{exc.timeout}s）", "returncode": -1}
        except FileNotFoundError:
            return {
                "ok": False,
                "error": "未找到 scrapy / Python，请先 pip install -r requirements.txt",
                "returncode": -1,
            }

        if completed.returncode != 0:
            tail = (completed.stderr or completed.stdout or "").strip()[-2000:]
            return {
                "ok": False,
                "error": f"scrapy 退出码 {completed.returncode}"
                + (f": {tail}" if tail else ""),
                "returncode": completed.returncode,
                "log_tail": tail,
            }
        return {
            "ok": True,
            "returncode": completed.returncode,
            "log_tail": (completed.stdout or "")[-500:],
        }


ua_news_service = UaNewsService()
