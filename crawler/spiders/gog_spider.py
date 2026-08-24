"""
GOG spider — verified public catalog JSON (2026-08):

  GET https://catalog.gog.com/v1/catalog
    ?limit=&productType=in:game&countryCode=&locale=&currencyCode=&order=&page=

无需鉴权。HTML 站有 Cloudflare，应走 catalog JSON，勿爬 HTML。
"""

from __future__ import annotations

import os
from urllib.parse import urlencode

import scrapy

from crawler.items import GameItem, PriceSnapshotItem, RankingItem, RatingItem


class GogSpider(scrapy.Spider):
    name = "gog"
    allowed_domains = ["catalog.gog.com", "api.gog.com", "www.gog.com", "embed.gog.com"]
    custom_settings = {
        "DOWNLOAD_DELAY": float(os.environ.get("GOG_DOWNLOAD_DELAY", "0.8")),
        "CONCURRENT_REQUESTS_PER_DOMAIN": 2,
        "ROBOTSTXT_OBEY": False,
    }

    def __init__(
        self,
        mode: str = "catalog",
        limit: int = 48,
        pages: int = 1,
        country: str = "CN",
        locale: str = "zh-Hans",
        currency: str = "CNY",
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.mode = mode
        self.limit = max(1, min(int(limit), 48))
        self.pages = max(1, min(int(pages), 10))
        self.country = country
        self.locale = locale
        self.currency = currency

    async def start(self):
        for request in self.start_requests():
            yield request

    def start_requests(self):
        for page in range(1, self.pages + 1):
            params = urlencode(
                {
                    "limit": self.limit,
                    "productType": "in:game",
                    "countryCode": self.country,
                    "locale": self.locale,
                    "currencyCode": self.currency,
                    "order": "desc:trending",
                    "page": page,
                }
            )
            yield scrapy.Request(
                f"https://catalog.gog.com/v1/catalog?{params}",
                callback=self.parse_catalog,
                meta={"page": page},
            )

    def parse_catalog(self, response):
        data = response.json()
        page = int(response.meta.get("page", 1))
        base_rank = (page - 1) * self.limit
        for offset, product in enumerate(data.get("products") or [], start=1):
            rank = base_rank + offset
            yield from self._emit_product(product)
            yield from self._emit_ranking(product, rank)

    def _emit_ranking(self, product: dict, rank: int):
        platform_id = str(product.get("id") or "")
        if not platform_id or not product.get("title"):
            return
        rating_raw = product.get("reviewsRating")
        score = None
        if rating_raw is not None:
            try:
                score = float(rating_raw) / 10.0
            except (TypeError, ValueError):
                score = None
        yield RankingItem(
            platform="gog",
            category="hot",
            rank=rank,
            platform_id=platform_id,
            title=product.get("title"),
            score=score,
            extra={
                "reviews_count": product.get("reviewsCount"),
                "slug": product.get("slug"),
            },
        )

    def _emit_product(self, product: dict):
        platform_id = str(product.get("id") or "")
        if not platform_id or not product.get("title"):
            return

        genres = [
            g.get("name")
            for g in (product.get("genres") or [])
            if isinstance(g, dict) and g.get("name")
        ]
        tags = [
            t.get("name")
            for t in (product.get("tags") or [])
            if isinstance(t, dict) and t.get("name")
        ]
        features = [
            f.get("name")
            for f in (product.get("features") or [])
            if isinstance(f, dict) and f.get("name")
        ]
        developers = product.get("developers") or []
        publishers = product.get("publishers") or []
        release = product.get("releaseDate") or product.get("storeReleaseDate") or ""
        # GOG uses YYYY.MM.DD
        release_date = release.replace(".", "-")[:10] if release else None

        cover = product.get("coverHorizontal") or product.get("coverVertical")
        store_url = product.get("storeLink") or (
            f"https://www.gog.com/game/{product.get('slug')}" if product.get("slug") else None
        )

        yield GameItem(
            platform="gog",
            platform_id=platform_id,
            title=product.get("title"),
            slug=product.get("slug"),
            developer=developers[0] if developers else None,
            publisher=publishers[0] if publishers else None,
            release_date=release_date,
            description=None,
            cover_url=cover,
            store_url=store_url,
            genres=genres,
            tags=list(dict.fromkeys([*tags, *features]))[:20],
            categories=features,
        )

        price = product.get("price") or {}
        final_money = price.get("finalMoney") or {}
        base_money = price.get("baseMoney") or {}
        try:
            amount = float(final_money.get("amount") or 0)
            original = float(base_money.get("amount") or amount)
        except (TypeError, ValueError):
            amount, original = 0.0, 0.0
        currency = final_money.get("currency") or self.currency
        discount_pct = 0
        if original > 0 and amount < original:
            discount_pct = int(round((1 - amount / original) * 100))

        yield PriceSnapshotItem(
            platform="gog",
            platform_id=platform_id,
            price=amount,
            original_price=original,
            discount_pct=discount_pct,
            currency=currency,
            is_free=amount == 0,
        )

        # reviewsRating is 0–50 in catalog (×10 style); normalize to 0–5
        rating_raw = product.get("reviewsRating")
        review_count = product.get("reviewsCount")
        if rating_raw is not None:
            try:
                score = float(rating_raw) / 10.0
            except (TypeError, ValueError):
                score = None
            if score is not None:
                yield RatingItem(
                    platform="gog",
                    platform_id=platform_id,
                    score=score,
                    max_score=5,
                    review_count=int(review_count) if review_count is not None else None,
                    review_label=None,
                    source="gog_catalog",
                )
