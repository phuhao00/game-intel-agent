"""
itch.io spider — official RSS feeds (docs: itch.io/docs/api/overview):

  https://itch.io/feed/featured.xml
  https://itch.io/feed/new.xml
  https://itch.io/games/top-rated.xml
  https://itch.io/games/price-free.xml

官方服务器端 API 仅限开发者自有游戏；RSS 为官方推荐订阅方式。
国内网络常 TCP 超时：支持 HTTPS_PROXY / HTTP_PROXY / ITCH_FEED_BASE 镜像前缀。
禁止造假数据；不可达时由 crawl_service 在 status 中明确报错。
"""

from __future__ import annotations

import os
import re
from urllib.parse import urljoin
from xml.etree import ElementTree as ET

import scrapy

from crawler.items import GameItem, NewsItem, RankingItem


def _feed_url(path: str) -> str:
    """Build feed URL; ITCH_FEED_BASE overrides host (e.g. proxy mirror)."""
    base = (os.environ.get("ITCH_FEED_BASE") or "https://itch.io").rstrip("/")
    if path.startswith("http"):
        return path
    return urljoin(base + "/", path.lstrip("/"))


class ItchSpider(scrapy.Spider):
    name = "itch"
    allowed_domains = ["itch.io"]
    custom_settings = {
        "DOWNLOAD_DELAY": float(os.environ.get("ITCH_DOWNLOAD_DELAY", "1.2")),
        "DOWNLOAD_TIMEOUT": float(os.environ.get("ITCH_DOWNLOAD_TIMEOUT", "60")),
        "RETRY_TIMES": int(os.environ.get("ITCH_RETRY_TIMES", "2")),
        "ROBOTSTXT_OBEY": False,
        "DOWNLOAD_HANDLERS": {
            "http": "scrapy.core.downloader.handlers.http11.HTTP11DownloadHandler",
            "https": "scrapy.core.downloader.handlers.http11.HTTP11DownloadHandler",
        },
    }

    FEED_PATHS = {
        "featured": "feed/featured.xml",
        "new": "feed/new.xml",
        "top": "games/top-rated.xml",
        "free": "games/price-free.xml",
    }

    def __init__(
        self,
        mode: str = "all",
        limit: int = 50,
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.mode = (mode or "all").strip().lower()
        self.limit = max(1, min(int(limit), 100))
        self._feed_ok = 0
        self._feed_fail = 0
        # Allow extra domains when using mirror base
        base = os.environ.get("ITCH_FEED_BASE") or ""
        if base:
            try:
                from urllib.parse import urlparse

                host = urlparse(base).hostname
                if host and host not in self.allowed_domains:
                    self.allowed_domains = list(self.allowed_domains) + [host]
            except Exception:
                pass

    def _modes(self) -> list[str]:
        if self.mode == "all":
            return list(self.FEED_PATHS.keys())
        if self.mode in self.FEED_PATHS:
            return [self.mode]
        return ["featured"]

    async def start(self):
        for request in self.start_requests():
            yield request

    def _proxy_meta(self) -> dict:
        proxy = (
            os.environ.get("HTTPS_PROXY")
            or os.environ.get("HTTP_PROXY")
            or os.environ.get("https_proxy")
            or os.environ.get("http_proxy")
            or os.environ.get("ITCH_PROXY")
        )
        meta: dict = {
            "download_timeout": float(os.environ.get("ITCH_DOWNLOAD_TIMEOUT", "60")),
        }
        if proxy:
            meta["proxy"] = proxy
        return meta

    def start_requests(self):
        for mode in self._modes():
            url = _feed_url(self.FEED_PATHS[mode])
            meta = self._proxy_meta()
            meta["feed_mode"] = mode
            yield scrapy.Request(
                url,
                callback=self.parse_feed,
                errback=self.feed_errback,
                headers={"Accept": "application/rss+xml, application/xml, text/xml, */*"},
                meta=meta,
                dont_filter=True,
            )

    def feed_errback(self, failure):
        self._feed_fail += 1
        mode = failure.request.meta.get("feed_mode")
        self.logger.error(
            "itch.io feed unreachable mode=%s url=%s err=%s "
            "(set HTTPS_PROXY or ITCH_FEED_BASE if behind firewall)",
            mode,
            failure.request.url,
            failure.value,
        )

    def closed(self, reason):
        if self._feed_ok == 0 and self._feed_fail > 0:
            self.logger.error(
                "itch.io all feeds failed (%s). No fake data written. "
                "Configure HTTPS_PROXY/HTTP_PROXY or ITCH_FEED_BASE.",
                self._feed_fail,
            )

    def parse_feed(self, response):
        mode = response.meta.get("feed_mode") or "featured"
        try:
            root = ET.fromstring(response.text)
        except ET.ParseError:
            self.logger.error("Failed to parse itch.io RSS mode=%s", mode)
            self._feed_fail += 1
            return

        self._feed_ok += 1
        items = root.findall("./channel/item")
        if not items:
            items = root.findall(".//{http://www.w3.org/2005/Atom}entry")

        count = 0
        for item in items:
            if count >= self.limit:
                break
            title = self._text(item, "title")
            link = self._text(item, "link") or self._attr_link(item)
            if not title or not link:
                continue
            title = title.strip()
            if len(title) < 2:
                continue

            platform_id = self._platform_id(link, title)
            summary = self._text(item, "description") or self._text(item, "summary")
            published = (
                self._text(item, "pubDate")
                or self._text(item, "published")
                or self._text(item, "updated")
            )
            author = self._text(item, "author") or self._creator(item)
            cover = self._first_img(summary)

            yield GameItem(
                platform="itch",
                platform_id=platform_id,
                title=title,
                slug=None,
                developer=author,
                publisher=author,
                release_date=None,
                description=self._strip_html(summary),
                cover_url=cover,
                store_url=link.strip(),
                tags=["itch.io", mode],
                genres=[],
                categories=[mode],
            )

            yield RankingItem(
                platform="itch",
                category=mode,
                rank=count + 1,
                platform_id=platform_id,
                title=title,
                score=None,
                extra={
                    "author": author,
                    "feed": mode,
                    "store_url": link.strip(),
                    "cover_url": cover,
                },
            )

            yield NewsItem(
                platform="itch",
                platform_id=platform_id,
                title=title,
                url=link.strip(),
                summary=self._strip_html(summary),
                published_at=published,
            )
            count += 1

    @staticmethod
    def _text(el, tag: str) -> str | None:
        node = el.find(tag)
        if node is not None and node.text:
            return node.text.strip()
        for child in el:
            if child.tag.endswith(tag) and child.text:
                return child.text.strip()
        return None

    @staticmethod
    def _attr_link(el) -> str | None:
        for child in el:
            if child.tag.endswith("link"):
                href = child.attrib.get("href")
                if href:
                    return href
                if child.text:
                    return child.text.strip()
        return None

    @staticmethod
    def _creator(el) -> str | None:
        for child in el:
            if child.tag.endswith("creator") and child.text:
                return child.text.strip()
        return None

    @staticmethod
    def _platform_id(url: str, title: str) -> str:
        m = re.search(r"https?://([^/]+)/([^/?#]+)", url.strip())
        if m and "itch.io" in m.group(1):
            return f"{m.group(1)}/{m.group(2)}"
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", title.strip().lower()).strip("-")
        return slug[:80] or url

    @staticmethod
    def _strip_html(html: str | None) -> str | None:
        if not html:
            return None
        text = re.sub(r"<[^>]+>", " ", html)
        text = re.sub(r"\s+", " ", text).strip()
        return text[:1500] if text else None

    @staticmethod
    def _first_img(html: str | None) -> str | None:
        if not html:
            return None
        m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', html, re.I)
        return m.group(1) if m else None
