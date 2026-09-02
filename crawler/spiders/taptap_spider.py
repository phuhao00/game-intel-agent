"""
TapTap spider — verified public endpoints (2026-08):

合规路径（生产推荐 mode=pages）:
  GET https://www.taptap.cn/top/{category}
      -> 解析 /app/{id} 链接 + 详情页 ld+json

排行榜 API (robots.txt Disallow /webapiv2/):
  GET https://www.taptap.cn/webapiv2/app-top/v2/hits
      -> mode=rankings 时使用，可能因 WAF/X-UA 失败
"""

from __future__ import annotations

import json
import re
from urllib.parse import urlencode

import scrapy

from crawler.items import GameItem, PriceSnapshotItem, RankingItem, RatingItem

RANKING_CATEGORIES = {
    "hot": "热门榜",
    "played": "热玩榜",
    "reserve": "预约榜",
    "sell": "热卖榜",
    "new": "新品榜",
    "exclusive": "独家榜",
}

_APP_ID_RE = re.compile(r"/app/(\d+)")


class TapTapSpider(scrapy.Spider):
    name = "taptap"
    allowed_domains = ["www.taptap.cn", "taptap.cn"]

    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "DOWNLOAD_DELAY": 3,
        "RETRY_TIMES": 3,
        "DOWNLOAD_HANDLERS": {
            "http": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
            "https": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
        },
        "TWISTED_REACTOR": "twisted.internet.asyncioreactor.AsyncioSelectorReactor",
        "PLAYWRIGHT_BROWSER_TYPE": "chromium",
        "PLAYWRIGHT_LAUNCH_OPTIONS": {"headless": True},
    }

    def __init__(
        self,
        mode: str = "pages",  # pages | rankings | detail
        category: str = "hot",
        app_id: str = "",
        limit: int = 50,
        fetch_details: str = "1",
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.mode = mode
        self.category = category
        self.app_id = app_id
        self.limit = int(limit)
        self.fetch_details = str(fetch_details).strip().lower() in {"1", "true", "yes", "on"}
        if self.mode == "rankings":
            self.custom_settings = {
                **self.custom_settings,
                "ROBOTSTXT_OBEY": False,
            }

    def _xua(self) -> str:
        return self.settings.get("TAPTAP_XUA", "")

    async def start(self):
        for request in self.start_requests():
            yield request

    def start_requests(self):
        if self.mode == "detail" and self.app_id:
            yield scrapy.Request(
                f"https://www.taptap.cn/app/{self.app_id}",
                callback=self.parse_detail_page,
                meta={"app_id": self.app_id},
            )
            return

        categories = (
            list(RANKING_CATEGORIES.keys())
            if self.category == "all"
            else [self.category]
        )
        for category in categories:
            if self.mode == "pages":
                yield from self._pages_ranking_request(category)
            else:
                yield from self._ranking_request(category)

    def _pages_ranking_request(self, category: str):
        yield scrapy.Request(
            f"https://www.taptap.cn/top/{category}",
            callback=self.parse_top_page,
            errback=self._pages_playwright_fallback,
            meta={"category": category},
            headers={
                "Referer": "https://www.taptap.cn/top/download",
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
            },
        )

    def _pages_playwright_fallback(self, failure):
        category = failure.request.meta.get("category", self.category)
        self.logger.warning("TapTap top page failed, retrying with Playwright: %s", failure)
        yield scrapy.Request(
            f"https://www.taptap.cn/top/{category}",
            callback=self.parse_top_page,
            meta={
                "playwright": True,
                "playwright_include_page": False,
                "category": category,
            },
        )

    def parse_top_page(self, response):
        category = response.meta["category"]
        board_name = RANKING_CATEGORIES.get(category, category)
        app_ids: list[str] = []
        seen: set[str] = set()

        for href in response.css("a[href*='/app/']::attr(href)").getall():
            match = _APP_ID_RE.search(href)
            if not match:
                continue
            app_id = match.group(1)
            if app_id in seen:
                continue
            seen.add(app_id)
            app_ids.append(app_id)
            if len(app_ids) >= min(self.limit, 50):
                break

        if not app_ids:
            self.logger.error(
                "TapTap pages mode found no app links on %s (status=%s)",
                response.url,
                response.status,
            )
            return

        for rank, app_id in enumerate(app_ids, start=1):
            yield RankingItem(
                platform="taptap",
                category=category,
                rank=rank,
                platform_id=app_id,
                title=None,
                score=None,
                extra={"board_name": board_name, "source": "top_page"},
            )
            yield scrapy.Request(
                f"https://www.taptap.cn/app/{app_id}",
                callback=self.parse_detail_page,
                meta={
                    "app_id": app_id,
                    "category": category,
                    "rank": rank,
                    "board_name": board_name,
                },
                dont_filter=True,
            )

    def _ranking_request(self, category: str):
        params = urlencode(
            {
                "platform": "android",
                "type_name": category,
                "from": 0,
                "limit": min(self.limit, 50),
                "X-UA": self._xua(),
            }
        )
        yield scrapy.Request(
            f"https://www.taptap.cn/webapiv2/app-top/v2/hits?{params}",
            headers={
                "Referer": f"https://www.taptap.cn/top/{category}",
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
            },
            callback=self.parse_rankings,
            errback=self.rankings_playwright_fallback,
            meta={"category": category},
        )

    def rankings_playwright_fallback(self, failure):
        category = failure.request.meta.get("category", self.category)
        self.logger.warning("API failed, retrying with Playwright: %s", failure)
        params = urlencode(
            {
                "platform": "android",
                "type_name": category,
                "from": 0,
                "limit": min(self.limit, 50),
                "X-UA": self._xua(),
            }
        )
        yield scrapy.Request(
            "https://www.taptap.cn/top/download",
            callback=self._playwright_then_rankings,
            meta={
                "playwright": True,
                "playwright_include_page": True,
                "rankings_url": f"https://www.taptap.cn/webapiv2/app-top/v2/hits?{params}",
                "category": category,
            },
        )

    async def _playwright_then_rankings(self, response):
        page = response.meta.get("playwright_page")
        category = response.meta["category"]
        rankings_url = response.meta["rankings_url"]
        try:
            if page is None:
                self.logger.error("Playwright page missing for TapTap API fallback")
                return
            api_response = await page.request.get(rankings_url)
            if api_response.status >= 400:
                self.logger.error("TapTap API fallback HTTP %s", api_response.status)
                return
            body = await api_response.text()
            data = json.loads(body)
            for item in self.parse_rankings_data(data, category):
                yield item
        except (json.JSONDecodeError, TypeError, KeyError) as exc:
            self.logger.error("TapTap Playwright fallback parse error: %s", exc)
        finally:
            if page is not None:
                await page.close()

    def parse_rankings(self, response):
        try:
            data = response.json()
        except json.JSONDecodeError:
            self.logger.error("TapTap API returned non-JSON (status=%s)", response.status)
            return
        if not data.get("success"):
            self.logger.error("TapTap API error: %s", data.get("data"))
            return
        yield from self.parse_rankings_data(data, response.meta["category"])

    def parse_rankings_data(self, data: dict, category: str):
        board_name = RANKING_CATEGORIES.get(category, category)
        for rank, entry in enumerate(data.get("data", {}).get("list", []), start=1):
            app = entry.get("app") or {}
            app_id = str(app.get("id", ""))
            stat = app.get("stat") or {}
            rating = stat.get("rating") or {}

            tags = [t.get("value") for t in app.get("tags", []) if t.get("value")]
            yield GameItem(
                platform="taptap",
                platform_id=app_id,
                title=app.get("title"),
                slug=app.get("readable_id"),
                developer=None,
                publisher=None,
                release_date=None,
                description=(app.get("description") or {}).get("text"),
                cover_url=(app.get("icon") or {}).get("url"),
                store_url=f"https://www.taptap.cn/app/{app_id}",
                tags=tags,
                genres=tags,
            )

            yield RankingItem(
                platform="taptap",
                category=category,
                rank=rank,
                platform_id=app_id,
                title=app.get("title"),
                score=float(rating.get("score")) if rating.get("score") else None,
                extra={
                    "board_name": board_name,
                    "review_count": stat.get("review_count"),
                    "hits_total": stat.get("hits_total"),
                    "reserve_count": stat.get("reserve_count"),
                    "fans_count": stat.get("fans_count"),
                    "tags": [t.get("value") for t in app.get("tags", [])],
                    "source": "ranking_api",
                },
            )

            if rating.get("score"):
                yield RatingItem(
                    platform="taptap",
                    platform_id=app_id,
                    score=float(rating.get("score")),
                    max_score=float(rating.get("max", 10)),
                    review_count=stat.get("review_count"),
                    review_label=None,
                    source="taptap_ranking_api",
                )

            price = app.get("price") or {}
            if price.get("taptap_current"):
                yield PriceSnapshotItem(
                    platform="taptap",
                    platform_id=app_id,
                    price=float(price["taptap_current"]) if price["taptap_current"] else 0,
                    original_price=None,
                    discount_pct=price.get("discount_rate", 0),
                    currency="CNY",
                    is_free=False,
                )

            if self.fetch_details and app_id and rank <= min(self.limit, 25):
                yield scrapy.Request(
                    f"https://www.taptap.cn/app/{app_id}",
                    callback=self.parse_detail_page,
                    meta={"app_id": app_id, "category": category, "rank": rank},
                    dont_filter=True,
                )

    def _page_title(self, response) -> str | None:
        for sel in (
            'meta[property="og:title"]::attr(content)',
            'meta[name="title"]::attr(content)',
            "h1::text",
            "title::text",
        ):
            val = response.css(sel).get()
            if val:
                cleaned = val.strip().split(" - ")[0].strip()
                if cleaned:
                    return cleaned
        return None

    def parse_detail_page(self, response):
        app_id = response.meta["app_id"]
        category = response.meta.get("category")
        rank = response.meta.get("rank")
        board_name = response.meta.get("board_name")
        title_from_page = self._page_title(response)
        parsed = False

        for script in response.css('script[type="application/ld+json"]::text').getall():
            try:
                ld = json.loads(script)
            except json.JSONDecodeError:
                continue
            if ld.get("@type") != "VideoGame":
                continue
            parsed = True
            genres = ld.get("genre", []) if isinstance(ld.get("genre"), list) else []
            yield GameItem(
                platform="taptap",
                platform_id=app_id,
                title=ld.get("name") or title_from_page,
                slug=None,
                developer=(ld.get("author") or {}).get("name") if isinstance(ld.get("author"), dict) else None,
                publisher=(ld.get("publisher") or {}).get("name") if isinstance(ld.get("publisher"), dict) else None,
                release_date=ld.get("datePublished"),
                description=ld.get("description"),
                cover_url=ld.get("image"),
                store_url=response.url,
                tags=[],
                genres=genres,
            )
            agg = ld.get("aggregateRating") or {}
            if agg.get("ratingValue"):
                yield RatingItem(
                    platform="taptap",
                    platform_id=app_id,
                    score=float(agg["ratingValue"]),
                    max_score=float(agg.get("bestRating", 10)),
                    review_count=int(agg.get("ratingCount", 0)),
                    review_label=None,
                    source="taptap_ldjson",
                )
                if category and rank:
                    yield RankingItem(
                        platform="taptap",
                        category=category,
                        rank=rank,
                        platform_id=app_id,
                        title=ld.get("name") or title_from_page,
                        score=float(agg["ratingValue"]),
                        extra={"board_name": board_name, "source": "ldjson"},
                    )

        if not parsed and response.status == 200:
            yield GameItem(
                platform="taptap",
                platform_id=app_id,
                title=title_from_page,
                slug=None,
                developer=None,
                publisher=None,
                release_date=None,
                description=None,
                cover_url=None,
                store_url=response.url,
                tags=[],
                genres=[],
            )
