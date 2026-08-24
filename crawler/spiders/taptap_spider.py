"""
TapTap spider — verified public endpoints (2026-08):

排行榜 API (需 X-UA 参数，robots.txt 明确 Disallow /webapiv2/):
  GET https://www.taptap.cn/webapiv2/app-top/v2/hits
      ?platform=android&type_name=hot&from=0&limit=10&X-UA={encoded}

游戏详情页 (允许爬取):
  GET https://www.taptap.cn/app/{app_id}
      -> application/ld+json VideoGame 块

热搜 (辅助):
  GET https://www.taptap.cn/webapiv2/search/v4/placeholder

合规说明: robots.txt 禁止 /webapiv2/，生产环境建议:
  1) 优先解析 /app/ 页面 SSR + ld+json
  2) 控制频率，仅采集公开排行榜摘要
  3) WAF 拦截时使用 Playwright 预热会话
"""

from __future__ import annotations

import json
from urllib.parse import quote, urlencode

import scrapy

from crawler.items import GameItem, PriceSnapshotItem, RankingItem, RatingItem

# TapTap 排行榜 type_name 映射 (已验证 hot 可用)
RANKING_CATEGORIES = {
    "hot": "热门榜",
    "played": "热玩榜",
    "reserve": "预约榜",
    "sell": "热卖榜",
    "new": "新品榜",
    "exclusive": "独家榜",
}


class TapTapSpider(scrapy.Spider):
    name = "taptap"
    allowed_domains = ["www.taptap.cn", "taptap.cn"]

    custom_settings = {
        "ROBOTSTXT_OBEY": False,  # webapiv2 被 robots 禁止；改用页面爬取模式时改回 True
        "DOWNLOAD_DELAY": 3,
    }

    def __init__(
        self,
        mode: str = "rankings",  # rankings | detail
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
            yield from self._ranking_request(category)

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
        """WAF / X-UA 失败时用 Playwright 预热后重试。"""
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
        page = response.meta["playwright_page"]
        rankings_url = response.meta["rankings_url"]
        api_response = await page.request.get(rankings_url)
        body = await api_response.text()
        await page.close()
        data = json.loads(body)
        for item in self.parse_rankings_data(data, response.meta["category"]):
            yield item

    def parse_rankings(self, response):
        data = response.json()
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
            rating = (stat.get("rating") or {})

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

            # Pull detail page for richer genre / ld+json tags (real HTML, not invented)
            if self.fetch_details and app_id and rank <= min(self.limit, 25):
                yield scrapy.Request(
                    f"https://www.taptap.cn/app/{app_id}",
                    callback=self.parse_detail_page,
                    meta={"app_id": app_id},
                    dont_filter=True,
                )

    def parse_detail_page(self, response):
        """从详情页 ld+json 提取（robots 合规路径）。"""
        app_id = response.meta["app_id"]
        for script in response.css('script[type="application/ld+json"]::text').getall():
            try:
                ld = json.loads(script)
            except json.JSONDecodeError:
                continue
            if ld.get("@type") != "VideoGame":
                continue
            yield GameItem(
                platform="taptap",
                platform_id=app_id,
                title=ld.get("name"),
                slug=None,
                developer=(ld.get("author") or {}).get("name") if isinstance(ld.get("author"), dict) else None,
                publisher=(ld.get("publisher") or {}).get("name") if isinstance(ld.get("publisher"), dict) else None,
                release_date=ld.get("datePublished"),
                description=ld.get("description"),
                cover_url=ld.get("image"),
                store_url=response.url,
                tags=[],
                genres=ld.get("genre", []) if isinstance(ld.get("genre"), list) else [],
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
