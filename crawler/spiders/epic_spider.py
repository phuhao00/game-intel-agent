"""
Epic Games Store spider — verified public endpoints (2026-08):

REST (免费游戏/促销):
  GET store-site-backend-static.ak.epicgames.com/freeGamesPromotions?locale=zh-CN&country=CN

GraphQL (目录搜索/详情):
  POST https://graphql.epicgames.com/graphql
  operation: searchStore (Catalog.searchStore)

无需 API Key，但 GraphQL schema 可能变更，需监控。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from urllib.parse import urlencode

import scrapy

from crawler.items import GameItem, PriceSnapshotItem, RankingItem


SEARCH_STORE_QUERY = """
query searchStoreQuery(
  $count: Int, $country: String!, $keywords: String,
  $start: Int, $sortBy: String, $sortDir: String,
  $withPrice: Boolean = true, $withPromotions: Boolean = true,
  $freeGame: Boolean, $onSale: Boolean
) {
  Catalog {
    searchStore(
      count: $count, country: $country, keywords: $keywords,
      start: $start, sortBy: $sortBy, sortDir: $sortDir,
      freeGame: $freeGame, onSale: $onSale
    ) {
      elements {
        title id namespace description effectiveDate productSlug urlSlug
        seller { name }
        developerDisplayName publisherDisplayName
        categories { path }
        tags { id }
        keyImages { type url }
        price(country: $country) @include(if: $withPrice) {
          totalPrice {
            discountPrice originalPrice discount currencyCode
            fmtPrice(locale: "zh-CN") { originalPrice discountPrice }
          }
        }
        promotions @include(if: $withPromotions) {
          promotionalOffers { promotionalOffers { startDate endDate } }
          upcomingPromotionalOffers { promotionalOffers { startDate endDate } }
        }
        catalogNs { mappings(pageType: "productHome") { pageSlug pageType } }
      }
      paging { count total }
    }
  }
}
"""


class EpicSpider(scrapy.Spider):
    name = "epic"
    allowed_domains = [
        "store-site-backend-static.ak.epicgames.com",
        "graphql.epicgames.com",
        "store.epicgames.com",
    ]

    custom_settings = {
        "DOWNLOAD_DELAY": float(os.environ.get("EPIC_DOWNLOAD_DELAY", "1")),
        "CONCURRENT_REQUESTS_PER_DOMAIN": 2,
    }

    def __init__(
        self,
        mode: str = "free_and_search",  # free | search | free_and_search | sale | free_search
        keywords: str = "",
        start: int = 0,
        count: int = 40,
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.mode = mode
        self.keywords = keywords
        # Do NOT assign self.start — Scrapy 2.13+ uses async def start()
        self.offset = int(start)
        self.count = int(count)

    async def start(self):
        for request in self.start_requests():
            yield request

    def start_requests(self):
        country = self.settings.get("EPIC_COUNTRY", "CN")
        locale = self.settings.get("EPIC_LOCALE", "zh-CN")

        if self.mode in ("free", "free_and_search"):
            params = urlencode({"locale": locale, "country": country})
            yield scrapy.Request(
                f"https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions?{params}",
                callback=self.parse_free_games,
            )
            if self.mode == "free":
                return

        # search / free_and_search / sale / free_search — GraphQL catalog
        if self.mode in ("search", "free_and_search", "sale", "free_search"):
            variables = {
                "count": self.count,
                "country": country,
                "keywords": self.keywords or None,
                "start": self.offset,
                "sortBy": "relevancy" if self.keywords else "releaseDate",
                "sortDir": "DESC",
                "withPrice": True,
                "withPromotions": True,
                "freeGame": True if self.mode == "free_search" else None,
                "onSale": True if self.mode == "sale" else None,
            }
            body = {"query": SEARCH_STORE_QUERY, "variables": variables}
            yield scrapy.Request(
                "https://graphql.epicgames.com/graphql",
                method="POST",
                headers={"Content-Type": "application/json"},
                body=json.dumps(body),
                callback=self.parse_graphql,
            )

    def parse_free_games(self, response):
        data = response.json()
        elements = self._free_game_elements(data)
        for rank, element in enumerate(elements, start=1):
            yield from self._emit_game(element)
            yield from self._emit_ranking(element, rank, "free")

    def parse_graphql(self, response):
        data = response.json()
        elements = (
            data.get("data", {})
            .get("Catalog", {})
            .get("searchStore", {})
            .get("elements", [])
        )
        for rank, element in enumerate(elements, start=1):
            yield from self._emit_game(element)
            yield from self._emit_ranking(element, rank, "popular")

    @staticmethod
    def _free_game_elements(data: dict) -> list:
        catalog = data.get("data", {}).get("Catalog") or {}
        search = catalog.get("searchStore") or {}
        elements = search.get("elements")
        if isinstance(elements, list) and elements:
            return elements
        promotions = catalog.get("freeGames") or {}
        current = promotions.get("promotions") or []
        upcoming = promotions.get("upcomingPromotions") or []
        out: list = []
        for promo in [*current, *upcoming]:
            if not isinstance(promo, dict):
                continue
            game = promo.get("game") or promo.get("promotionalOffers")
            if isinstance(game, dict) and game.get("id"):
                out.append(game)
            elif isinstance(game, list):
                for item in game:
                    if isinstance(item, dict) and item.get("id"):
                        out.append(item)
        return out

    def _emit_ranking(self, element: dict, rank: int, category: str):
        offer_id = element.get("id")
        namespace = element.get("namespace")
        if not offer_id or not namespace:
            return
        platform_id = f"{namespace}:{offer_id}"
        yield RankingItem(
            platform="epic",
            category=category,
            rank=rank,
            platform_id=platform_id,
            title=element.get("title"),
            score=None,
            extra={"slug": element.get("productSlug") or element.get("urlSlug")},
        )

    def _emit_game(self, element: dict):
        offer_id = element.get("id")
        namespace = element.get("namespace")
        platform_id = f"{namespace}:{offer_id}"
        slug = element.get("productSlug") or element.get("urlSlug")
        store_url = f"https://store.epicgames.com/zh-CN/p/{slug}" if slug else None

        cover = next(
            (img["url"] for img in element.get("keyImages", []) if img.get("type") == "Thumbnail"),
            None,
        )
        categories = [c.get("path") for c in element.get("categories", []) if c.get("path")]
        # Derive coarse genres from category paths (e.g. games/edition/base → keep last meaningful)
        genres = []
        for path in categories:
            parts = [p for p in str(path).split("/") if p and p not in {"games", "edition", "base", "addons"}]
            genres.extend(parts)
        genres = list(dict.fromkeys(genres))[:8]
        tags = list(dict.fromkeys([*genres, *categories]))

        yield GameItem(
            platform="epic",
            platform_id=platform_id,
            title=element.get("title"),
            slug=slug,
            developer=element.get("developerDisplayName")
            or (element.get("seller") or {}).get("name"),
            publisher=element.get("publisherDisplayName"),
            release_date=(element.get("effectiveDate") or "")[:10] or None,
            description=element.get("description"),
            cover_url=cover,
            store_url=store_url,
            categories=categories,
            tags=tags,
            genres=genres,
        )

        price = (element.get("price") or {}).get("totalPrice") or {}
        original = price.get("originalPrice")
        discount = price.get("discountPrice")
        currency = price.get("currencyCode", "CNY")
        decimals = (price.get("currencyInfo") or {}).get("decimals", 2)
        divisor = 10**decimals

        yield PriceSnapshotItem(
            platform="epic",
            platform_id=platform_id,
            price=(discount or 0) / divisor,
            original_price=(original or 0) / divisor,
            discount_pct=int((price.get("discount") or 0) / divisor * 100) if original else 0,
            currency=currency,
            is_free=(discount == 0 and original and original > 0),
        )
