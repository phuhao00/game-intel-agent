"""RSS spider for UA / marketing related news — writes to news_items with platform=ua."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import feedparser
import scrapy

from api.db import ROOT
from crawler.items import NewsItem

UA_PLATFORM = "ua"


def _load_feeds() -> list[dict]:
    path = ROOT / "data" / "ua_news_feeds.json"
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return list(raw.get("feeds") or [])
    except (OSError, json.JSONDecodeError):
        return []


def _entry_matches(entry: dict, keywords: list[str]) -> bool:
    if not keywords:
        return True
    hay = " ".join(
        [
            str(entry.get("title") or ""),
            str(entry.get("summary") or ""),
            str(entry.get("description") or ""),
        ]
    ).lower()
    return any(kw.lower() in hay for kw in keywords)


class UaNewsSpider(scrapy.Spider):
    """Fetch public RSS feeds for UA/marketing news; filter by keywords; skip failures."""

    name = "ua_news"
    custom_settings = {
        "DOWNLOAD_DELAY": 1,
        "ROBOTSTXT_OBEY": True,
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.feeds = _load_feeds()
        self.stats: dict[str, int] = {"fetched": 0, "matched": 0, "skipped": 0}

    async def start(self):
        if not self.feeds:
            self.logger.warning("no feeds configured in data/ua_news_feeds.json")
            return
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
                    "keywords": feed.get("keywords") or [],
                },
                dont_filter=True,
            )

    def handle_error(self, failure):
        feed_id = failure.request.meta.get("feed_id", "unknown")
        self.logger.warning("feed %s failed: %s", feed_id, failure.value)
        self.stats["skipped"] += 1

    def parse_feed(self, response):
        feed_id = response.meta["feed_id"]
        feed_name = response.meta["feed_name"]
        keywords = response.meta["keywords"]
        parsed = feedparser.parse(response.text)
        if parsed.bozo and not parsed.entries:
            self.logger.warning("feed %s parse error: %s", feed_id, parsed.bozo_exception)
            self.stats["skipped"] += 1
            return

        for entry in parsed.entries:
            self.stats["fetched"] += 1
            if not _entry_matches(entry, keywords):
                continue
            self.stats["matched"] += 1
            published = None
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                published = datetime(
                    *entry.published_parsed[:6], tzinfo=timezone.utc
                ).isoformat()
            summary = entry.get("summary") or entry.get("description")
            if summary and len(summary) > 500:
                summary = summary[:497] + "..."
            yield NewsItem(
                platform=UA_PLATFORM,
                platform_id=feed_id,
                title=entry.get("title") or f"[{feed_name}] 无标题",
                url=entry.get("link"),
                summary=summary,
                published_at=published,
            )

    def closed(self, reason):
        self.logger.info(
            "ua_news done reason=%s stats=%s",
            reason,
            self.stats,
        )
