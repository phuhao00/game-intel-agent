"""Industry intelligence spider — producers, trends, global company moves."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

import feedparser
import scrapy

from api.db import ROOT, db_path
from crawler.items import NewsItem

INDUSTRY_PLATFORM = "industry"
CONFIG_PATH = ROOT / "data" / "industry_intel_feeds.json"
_TAG_RE = re.compile(r"<[^>]+>")


def _load_config() -> dict:
    if not CONFIG_PATH.exists():
        return {"feeds": [], "classification": {}}
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"feeds": [], "classification": {}}


def _strip_html(text: str | None) -> str:
    if not text:
        return ""
    cleaned = _TAG_RE.sub(" ", unescape(text))
    return re.sub(r"\s+", " ", cleaned).strip()


def _matches(hay: str, kw: str) -> bool:
    k = kw.lower().strip()
    if not k:
        return False
    if len(k) <= 3 or k in {"vr", "ar", "ai", "ea", "king"}:
        return re.search(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", hay) is not None
    return k in hay


def _classify(text: str, rules: dict[str, list[str]]) -> list[str]:
    hay = text.lower()
    hits: list[str] = []
    for category, keywords in rules.items():
        if any(_matches(hay, kw) for kw in keywords):
            hits.append(category)
    return hits or ["general"]


def _top_steam_app_ids(limit: int) -> list[str]:
    try:
        conn = sqlite3.connect(str(db_path()))
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT platform_id FROM games
            WHERE platform='steam'
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        conn.close()
        return [str(r["platform_id"]) for r in rows if r["platform_id"]]
    except sqlite3.Error:
        return []


class IndustryIntelSpider(scrapy.Spider):
    """Aggressive but public-source industry intel: RSS + Reddit + Steam official news."""

    name = "industry_intel"
    allowed_domains = [
        "www.gamedeveloper.com",
        "www.gamesindustry.biz",
        "www.rockpapershotgun.com",
        "www.pcgamer.com",
        "www.eurogamer.net",
        "www.polygon.com",
        "venturebeat.com",
        "feeds.feedburner.com",
        "itch.io",
        "www.reddit.com",
        "old.reddit.com",
        "www.yystv.cn",
        "36kr.com",
        "www.gamelook.com.cn",
        "store.steampowered.com",
    ]

    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "DOWNLOAD_DELAY": 0.5,
        "CONCURRENT_REQUESTS": 16,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 4,
        "RETRY_TIMES": 2,
    }

    def __init__(
        self,
        steam_news_limit: str = "30",
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.cfg = _load_config()
        self.feeds = list(self.cfg.get("feeds") or [])
        self.rules = dict(self.cfg.get("classification") or {})
        self.steam_news_limit = max(0, min(80, int(steam_news_limit or 0)))
        self.stats: dict[str, int] = {
            "feeds_ok": 0,
            "feeds_fail": 0,
            "entries": 0,
            "saved": 0,
            "steam_news": 0,
        }

    async def start(self):
        for request in self.start_requests():
            yield request

    def start_requests(self):
        if not self.feeds:
            self.logger.warning("no feeds in %s", CONFIG_PATH)
        for feed in self.feeds:
            url = feed.get("url")
            if not url:
                continue
            yield scrapy.Request(
                url,
                callback=self.parse_feed,
                errback=self.handle_error,
                meta={
                    "feed_id": feed.get("id", "unknown"),
                    "feed_name": feed.get("name", "unknown"),
                    "feed_region": feed.get("region", "global"),
                },
                headers={"User-Agent": "game-intel-agent/1.0 (+public RSS reader)"},
                dont_filter=True,
            )

        cc = self.settings.get("STEAM_CC", "cn").upper()
        lang = self.settings.get("STEAM_LANG", "schinese")
        for app_id in _top_steam_app_ids(self.steam_news_limit):
            yield scrapy.Request(
                f"https://store.steampowered.com/feeds/news/app/{app_id}/?cc={cc}&l={lang}",
                callback=self.parse_steam_news,
                errback=self.handle_error,
                meta={"app_id": app_id, "feed_id": f"steam_{app_id}"},
                dont_filter=True,
            )

    def handle_error(self, failure):
        feed_id = failure.request.meta.get("feed_id", "unknown")
        self.logger.warning("industry feed %s failed: %s", feed_id, failure.value)
        self.stats["feeds_fail"] += 1

    def parse_feed(self, response):
        feed_id = response.meta["feed_id"]
        feed_name = response.meta["feed_name"]
        parsed = feedparser.parse(response.text)
        if parsed.bozo and not parsed.entries:
            self.logger.warning("feed %s parse error: %s", feed_id, parsed.bozo_exception)
            self.stats["feeds_fail"] += 1
            return

        self.stats["feeds_ok"] += 1
        for entry in parsed.entries:
            self.stats["entries"] += 1
            title = entry.get("title") or f"[{feed_name}] 无标题"
            summary_raw = entry.get("summary") or entry.get("description") or ""
            summary = _strip_html(summary_raw)
            if len(summary) > 600:
                summary = summary[:597] + "..."
            blob = f"{title} {summary}"
            categories = _classify(blob, self.rules)
            published = None
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                published = datetime(
                    *entry.published_parsed[:6], tzinfo=timezone.utc
                ).isoformat()

            # platform_id = primary category; summary prefix carries all tags
            primary = categories[0]
            tag_note = ",".join(categories)
            if tag_note and tag_note != "general":
                summary = f"[{tag_note}] {summary}".strip()

            yield NewsItem(
                platform=INDUSTRY_PLATFORM,
                platform_id=primary,
                title=title,
                url=entry.get("link"),
                summary=summary or None,
                published_at=published,
            )
            self.stats["saved"] += 1

    def parse_steam_news(self, response):
        app_id = response.meta["app_id"]
        feed = feedparser.parse(response.text)
        if feed.bozo and not feed.entries:
            return
        self.stats["steam_news"] += len(feed.entries)
        for entry in feed.entries:
            title = entry.get("title") or f"Steam news {app_id}"
            summary = _strip_html(entry.get("summary") or "")
            blob = f"{title} {summary}"
            categories = _classify(blob, self.rules)
            published = None
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                published = datetime(
                    *entry.published_parsed[:6], tzinfo=timezone.utc
                ).isoformat()
            primary = categories[0]
            tag_note = ",".join(categories)
            if tag_note and tag_note != "general":
                summary = f"[steam:{app_id}|{tag_note}] {summary}".strip()
            else:
                summary = f"[steam:{app_id}] {summary}".strip()
            yield NewsItem(
                platform=INDUSTRY_PLATFORM,
                platform_id=primary,
                title=title,
                url=entry.get("link"),
                summary=summary or None,
                published_at=published,
            )
            self.stats["saved"] += 1

    def closed(self, reason):
        self.logger.info("industry_intel done reason=%s stats=%s", reason, self.stats)
