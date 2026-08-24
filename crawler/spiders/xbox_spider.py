"""
Xbox / Microsoft Store spider — verified endpoints (2026-08):

1) Game Pass SIGLS (product id list, no auth):
   GET https://catalog.gamepass.com/sigls/v2?id={channel}&language=&market=

2) Display Catalog (metadata + price):
   GET https://displaycatalog.mp.microsoft.com/v7.0/products
     ?bigIds=ID1,ID2&market=&languages=&fieldsTemplate=Details

reco-public.rec.mp.microsoft.com 在部分网络 DNS 不可达，故以 Game Pass 目录为入口。
"""

from __future__ import annotations

from urllib.parse import urlencode

import scrapy

from crawler.items import GameItem, PriceSnapshotItem, RankingItem, RatingItem

# Console / All games SIGL — verified with market=US (CN market often 404)
DEFAULT_SIGL = "29a81209-df6f-41fd-a528-2ae6b91f719c"
# PC Game Pass alternate (also US-only for SIGLS list)
PC_SIGL = "fdd9e2a7-0fee-49f6-ad69-4354098401ff"


class XboxSpider(scrapy.Spider):
    name = "xbox"
    allowed_domains = [
        "catalog.gamepass.com",
        "displaycatalog.mp.microsoft.com",
        "www.xbox.com",
        "www.microsoft.com",
    ]
    custom_settings = {
        "DOWNLOAD_DELAY": 0.6,
        "ROBOTSTXT_OBEY": False,
        "HTTPERROR_ALLOWED_CODES": [404],
    }

    def __init__(
        self,
        mode: str = "gamepass",
        limit: int = 40,
        market: str = "CN",
        language: str = "zh-CN",
        sigl_id: str = DEFAULT_SIGL,
        big_ids: str = "",
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.mode = mode
        self.limit = max(1, min(int(limit), 120))
        self.market = market
        self.language = language
        self.sigl_id = sigl_id
        self.big_ids = [x.strip() for x in big_ids.split(",") if x.strip()]

    async def start(self):
        for request in self.start_requests():
            yield request

    def start_requests(self):
        if self.big_ids:
            yield from self._catalog_batches(self.big_ids[: self.limit])
            return

        # SIGLS list endpoint is reliable on US; CN market frequently 404s
        params = urlencode(
            {
                "id": self.sigl_id,
                "language": "en-us",
                "market": "US",
            }
        )
        yield scrapy.Request(
            f"https://catalog.gamepass.com/sigls/v2?{params}",
            callback=self.parse_sigls,
            errback=self.sigls_errback,
            dont_filter=True,
            meta={"handle_httpstatus_list": [404]},
        )

    def sigls_errback(self, failure):
        self.logger.warning("SIGLS failed (%s), trying PC channel", failure.value)
        params = urlencode(
            {"id": PC_SIGL, "language": "en-us", "market": "US"}
        )
        yield scrapy.Request(
            f"https://catalog.gamepass.com/sigls/v2?{params}",
            callback=self.parse_sigls,
            dont_filter=True,
        )

    def parse_sigls(self, response):
        if response.status != 200:
            self.logger.warning("SIGLS HTTP %s — retry PC channel", response.status)
            params = urlencode(
                {"id": PC_SIGL, "language": "en-us", "market": "US"}
            )
            yield scrapy.Request(
                f"https://catalog.gamepass.com/sigls/v2?{params}",
                callback=self.parse_sigls_strict,
                dont_filter=True,
            )
            return
        yield from self._parse_sigls_body(response)

    def parse_sigls_strict(self, response):
        yield from self._parse_sigls_body(response)

    def _parse_sigls_body(self, response):
        try:
            data = response.json()
        except Exception:
            self.logger.error("SIGLS JSON parse failed")
            return
        ids = [
            item["id"]
            for item in data
            if isinstance(item, dict) and item.get("id")
        ][: self.limit]
        if not ids:
            self.logger.warning("Game Pass SIGLS returned no product ids")
            return
        for rank, product_id in enumerate(ids, start=1):
            yield RankingItem(
                platform="xbox",
                category="gamepass",
                rank=rank,
                platform_id=product_id,
                title=None,
                score=None,
                extra={"sigl_id": self.sigl_id},
            )
        yield from self._catalog_batches(ids)

    def _catalog_batches(self, ids: list[str]):
        chunk = 10
        for i in range(0, len(ids), chunk):
            batch = ids[i : i + chunk]
            params = urlencode(
                {
                    "bigIds": ",".join(batch),
                    "market": self.market,
                    "languages": self.language,
                    "fieldsTemplate": "Details",
                }
            )
            yield scrapy.Request(
                f"https://displaycatalog.mp.microsoft.com/v7.0/products?{params}",
                callback=self.parse_catalog,
            )

    def parse_catalog(self, response):
        data = response.json()
        for product in data.get("Products") or []:
            yield from self._emit_product(product)

    def _emit_product(self, product: dict):
        platform_id = product.get("ProductId")
        locs = product.get("LocalizedProperties") or []
        if not platform_id or not locs:
            return
        loc = locs[0]
        title = loc.get("ProductTitle")
        if not title:
            return

        images = loc.get("Images") or []
        cover = None
        for pref in ("Poster", "BoxArt", "SuperHeroImage", "Tile", "Logo"):
            cover = next(
                (img.get("Uri") for img in images if img.get("ImagePurpose") == pref),
                None,
            )
            if cover:
                break
        if not cover and images:
            cover = images[0].get("Uri")

        categories = [
            c.get("DisplayName") or c.get("Name")
            for c in (
                (product.get("Properties") or {}).get("Categories")
                or product.get("Categories")
                or []
            )
            if isinstance(c, dict)
        ]
        # Categories sometimes plain strings
        if not categories:
            raw = (product.get("Properties") or {}).get("Category")
            if isinstance(raw, str):
                categories = [raw]

        store_url = f"https://www.xbox.com/{self.language.lower()}/games/store/a/{platform_id}"

        yield GameItem(
            platform="xbox",
            platform_id=platform_id,
            title=title,
            slug=None,
            developer=loc.get("DeveloperName"),
            publisher=loc.get("PublisherName"),
            release_date=(product.get("MarketProperties") or [{}])[0].get("OriginalReleaseDate", "")[:10]
            or None,
            description=loc.get("ProductDescription") or loc.get("ShortDescription"),
            cover_url=cover,
            store_url=store_url,
            genres=categories[:8],
            tags=categories[:12],
            categories=categories,
        )

        sku = (product.get("DisplaySkuAvailabilities") or [{}])[0]
        availability = (sku.get("Availabilities") or [{}])[0]
        price_info = (availability.get("OrderManagementData") or {}).get("Price") or {}
        list_price = price_info.get("ListPrice")
        msrp = price_info.get("MSRP")
        if list_price is not None:
            try:
                price = float(list_price)
                original = float(msrp if msrp is not None else list_price)
            except (TypeError, ValueError):
                price, original = None, None
            if price is not None:
                discount_pct = 0
                if original and original > 0 and price < original:
                    discount_pct = int(round((1 - price / original) * 100))
                yield PriceSnapshotItem(
                    platform="xbox",
                    platform_id=platform_id,
                    price=price,
                    original_price=original,
                    discount_pct=discount_pct,
                    currency=price_info.get("CurrencyCode") or "USD",
                    is_free=price == 0,
                )

        # AverageRating if present
        rating = None
        for mp in product.get("MarketProperties") or []:
            if mp.get("AverageRating") is not None:
                rating = mp
                break
        if rating and rating.get("AverageRating") is not None:
            yield RatingItem(
                platform="xbox",
                platform_id=platform_id,
                score=float(rating["AverageRating"]),
                max_score=5,
                review_count=rating.get("RatingCount"),
                review_label=None,
                source="xbox_displaycatalog",
            )
