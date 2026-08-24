"""
Steam spider — verified public endpoints (2026-08):

- GET store.steampowered.com/api/appdetails?appids={id}&cc=cn&l=schinese
- GET store.steampowered.com/api/storesearch/?term={q}&l=schinese&cc=cn
- GET store.steampowered.com/api/featuredcategories/?cc=cn&l=schinese
- GET store.steampowered.com/appreviews/{id}?json=1&filter=summary&...
- GET api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid={id}
- RSS  store.steampowered.com/feeds/news/app/{id}/?cc=CN&l=schinese  (辅助)
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from urllib.parse import urlencode

import scrapy

from crawler.items import (
    GameItem,
    NewsItem,
    PlayerStatItem,
    PriceSnapshotItem,
    RankingItem,
    RatingItem,
)

_STEAM_RANKING_CATEGORIES = {
    "topsellers": "top_sellers",
    "specials": "specials",
    "newreleases": "new",
    "comingsoon": "coming_soon",
    "topwishlist": "wishlist",
    "dailydeal": "daily_deal",
}

_DEFAULT_GENRE_TERMS = (
    "rpg,action,indie,strategy,adventure,simulation,horror,roguelike,"
    "shooter,survival,puzzle,racing,sports,metroidvania,co-op,card"
)


def _steam_ranking_category(block_key: str) -> str | None:
    # Numeric spotlight keys (0-6) → featured（精选）
    if str(block_key).isdigit():
        return "featured"
    normalized = block_key.lower().replace("_", "").replace("-", "")
    return _STEAM_RANKING_CATEGORIES.get(normalized)


class SteamSpider(scrapy.Spider):
    name = "steam"
    allowed_domains = ["store.steampowered.com", "api.steampowered.com"]

    custom_settings = {
        "DOWNLOAD_DELAY": float(os.environ.get("STEAM_DOWNLOAD_DELAY", "1.5")),
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
    }

    def __init__(
        self,
        app_ids: str = "730,570,440",
        search_term: str = "",
        mode: str = "apps",  # apps | featured | search
        max_apps: int = 90,
        max_featured: int = 90,
        genre_terms: str = "",
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.app_ids = [a.strip() for a in app_ids.split(",") if a.strip()]
        self.search_term = search_term
        self.mode = (mode or "apps").strip().lower()
        self.max_featured = max(1, min(int(max_apps or max_featured), 120))
        raw_genres = genre_terms.strip() or _DEFAULT_GENRE_TERMS
        self.genre_terms = [t.strip() for t in raw_genres.split(",") if t.strip()]
        self._queued_ids: set[str] = set()

    async def start(self):
        # Scrapy >=2.18 only calls start(); keep start_requests for older versions.
        for request in self.start_requests():
            yield request

    def start_requests(self):
        cc = self.settings.get("STEAM_CC", "cn")
        lang = self.settings.get("STEAM_LANG", "schinese")

        if self.mode == "featured":
            params = urlencode({"cc": cc, "l": lang})
            yield scrapy.Request(
                f"https://store.steampowered.com/api/featuredcategories/?{params}",
                callback=self.parse_featured,
                meta={"cc": cc, "lang": lang, "seed_ids": list(self.app_ids)},
            )
            # Multi-genre storesearch to expand high-quality app coverage
            for term in self.genre_terms:
                sparams = urlencode({"term": term, "l": lang, "cc": cc})
                yield scrapy.Request(
                    f"https://store.steampowered.com/api/storesearch/?{sparams}",
                    callback=self.parse_search,
                    meta={"cc": cc, "lang": lang, "genre_term": term},
                    dont_filter=True,
                )
            return

        if self.search_term or self.mode == "search":
            term = self.search_term or "rpg"
            params = urlencode({"term": term, "l": lang, "cc": cc})
            yield scrapy.Request(
                f"https://store.steampowered.com/api/storesearch/?{params}",
                callback=self.parse_search,
                meta={"cc": cc, "lang": lang},
            )
            return

        for app_id in self.app_ids:
            yield from self._requests_for_app(app_id, cc, lang)

    def parse_featured(self, response):
        """Pull IDs from featuredcategories; write rankings incl. featured spotlights."""
        cc = response.meta["cc"]
        lang = response.meta["lang"]
        seed = response.meta.get("seed_ids") or []
        data = response.json()
        ids: list[str] = []
        seen: set[str] = set()
        featured_rank = 0
        featured_ids: set[str] = set()

        def _add(app_id: str):
            if not app_id or app_id in seen:
                return
            seen.add(app_id)
            ids.append(app_id)

        def _emit_featured(app_id: str, title: str, source_block: str, item: dict):
            nonlocal featured_rank
            if app_id in featured_ids or not title:
                return
            featured_ids.add(app_id)
            featured_rank += 1
            store_url = f"https://store.steampowered.com/app/{app_id}/"
            yield GameItem(
                platform="steam",
                platform_id=app_id,
                title=title,
                slug=None,
                developer=None,
                publisher=None,
                release_date=None,
                description=None,
                cover_url=None,
                store_url=store_url,
                genres=[],
                categories=[],
                tags=[],
            )
            yield RankingItem(
                platform="steam",
                category="featured",
                rank=featured_rank,
                platform_id=app_id,
                title=title,
                score=None,
                extra={
                    "source_block": source_block,
                    "discount_percent": item.get("discount_percent"),
                    "store_url": store_url,
                },
            )

        for sid in seed:
            _add(str(sid))

        # Collect top_sellers items for featured fill after spotlights
        top_seller_items: list[tuple[str, str, dict]] = []

        for key, block in data.items():
            if not isinstance(block, dict):
                continue
            items = block.get("items") or []
            if not isinstance(items, list):
                continue
            category = _steam_ranking_category(key)
            for rank, item in enumerate(items, start=1):
                if not isinstance(item, dict):
                    continue
                raw = item.get("id")
                if raw is None:
                    continue
                app_id = str(raw)
                title = (item.get("name") or "").strip()
                if not title:
                    continue
                _add(app_id)
                store_url = f"https://store.steampowered.com/app/{app_id}/"
                if category == "featured":
                    yield from _emit_featured(app_id, title, key, item)
                    continue
                if category == "top_sellers":
                    top_seller_items.append((app_id, title, item))
                if not category:
                    continue
                yield GameItem(
                    platform="steam",
                    platform_id=app_id,
                    title=title,
                    slug=None,
                    developer=None,
                    publisher=None,
                    release_date=None,
                    description=None,
                    cover_url=None,
                    store_url=store_url,
                    genres=[],
                    categories=[],
                    tags=[],
                )
                yield RankingItem(
                    platform="steam",
                    category=category,
                    rank=rank,
                    platform_id=app_id,
                    title=title,
                    score=None,
                    extra={
                        "source_block": key,
                        "discount_percent": item.get("discount_percent"),
                        "store_url": store_url,
                    },
                )

        # 精选 = Spotlights + 畅销补足（保证 Dashboard「精选」有足够真实条目）
        for app_id, title, item in top_seller_items:
            if featured_rank >= 20:
                break
            yield from _emit_featured(app_id, title, "top_sellers_fill", item)

        self.logger.info(
            "featuredcategories collected %s app ids (cap %s)",
            len(ids),
            self.max_featured,
        )
        for app_id in ids[: self.max_featured]:
            yield from self._requests_for_app(app_id, cc, lang)

    def _requests_for_app(self, app_id: str, cc: str, lang: str):
        if app_id in self._queued_ids:
            return
        if len(self._queued_ids) >= self.max_featured:
            return
        self._queued_ids.add(app_id)
        params = urlencode({"appids": app_id, "cc": cc, "l": lang})
        yield scrapy.Request(
            f"https://store.steampowered.com/api/appdetails?{params}",
            callback=self.parse_appdetails,
            meta={"app_id": app_id, "cc": cc, "lang": lang},
        )
        review_params = urlencode(
            {
                "json": "1",
                "filter": "summary",
                "purchase_type": "all",
                "num_per_page": "0",
                "language": "all",
            }
        )
        yield scrapy.Request(
            f"https://store.steampowered.com/appreviews/{app_id}?{review_params}",
            callback=self.parse_reviews,
            meta={"app_id": app_id},
        )
        yield scrapy.Request(
            f"https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid={app_id}",
            callback=self.parse_players,
            meta={"app_id": app_id},
        )

    def parse_search(self, response):
        data = response.json()
        cc = response.meta["cc"]
        lang = response.meta["lang"]
        for item in data.get("items", []):
            app_id = str(item.get("id") or "")
            if not app_id:
                continue
            # Skip non-game store items when type present
            item_type = str(item.get("type") or "").lower()
            if item_type and item_type not in {"app", "game", ""}:
                continue
            yield from self._requests_for_app(app_id, cc, lang)

    def parse_appdetails(self, response):
        app_id = response.meta["app_id"]
        payload = response.json().get(app_id, {})
        if not payload.get("success"):
            self.logger.warning("appdetails failed for %s", app_id)
            return

        data = payload["data"]
        # Skip DLC / music / non-games
        app_type = str(data.get("type") or "").lower()
        if app_type and app_type not in {"game", "application"}:
            # Steam marks real games as "game"; drop dlc/music/mod/...
            if app_type in {"dlc", "music", "demo", "advertising", "mod", "video", "series"}:
                self.logger.info("skip non-game type=%s app=%s", app_type, app_id)
                return
        title = (data.get("name") or "").strip()
        if not title:
            return

        genres = [
            g.get("description")
            for g in data.get("genres", [])
            if g.get("description") and str(g.get("description")).strip()
        ]
        categories = [
            c.get("description")
            for c in data.get("categories", [])
            if c.get("description") and str(c.get("description")).strip()
        ]
        # Tags for invest/combo = genres only (categories are store features like
        # Family Sharing / Cloud Save — kept separately, not mixed into tags)
        tags = list(dict.fromkeys(genres))

        yield GameItem(
            platform="steam",
            platform_id=app_id,
            title=title,
            slug=None,
            developer=", ".join(data.get("developers", [])),
            publisher=", ".join(data.get("publishers", [])),
            release_date=data.get("release_date", {}).get("date"),
            description=data.get("short_description"),
            cover_url=data.get("header_image"),
            store_url=f"https://store.steampowered.com/app/{app_id}/",
            genres=genres,
            categories=categories,
            tags=tags,
        )

        price_overview = data.get("price_overview") or {}
        if data.get("is_free"):
            yield PriceSnapshotItem(
                platform="steam",
                platform_id=app_id,
                price=0.0,
                original_price=0.0,
                discount_pct=0,
                currency=price_overview.get("currency", "CNY"),
                is_free=True,
            )
        elif price_overview:
            yield PriceSnapshotItem(
                platform="steam",
                platform_id=app_id,
                price=price_overview.get("final", 0) / 100,
                original_price=price_overview.get("initial", 0) / 100,
                discount_pct=price_overview.get("discount_percent", 0),
                currency=price_overview.get("currency", "CNY"),
                is_free=False,
            )

    def parse_reviews(self, response):
        app_id = response.meta["app_id"]
        data = response.json()
        if data.get("success") != 1:
            return
        summary = data.get("query_summary", {})
        yield RatingItem(
            platform="steam",
            platform_id=app_id,
            score=summary.get("review_score"),
            max_score=10,
            review_count=summary.get("total_reviews"),
            review_label=summary.get("review_score_desc"),
            source="steam_appreviews",
        )

    def parse_players(self, response):
        app_id = response.meta["app_id"]
        resp = response.json().get("response", {})
        if resp.get("result") != 1:
            return
        yield PlayerStatItem(
            platform="steam",
            platform_id=app_id,
            player_count=resp.get("player_count"),
            source="steam_player_api",
        )


class SteamNewsSpider(scrapy.Spider):
    """辅助 spider：解析 Steam 官方 RSS，不替代主爬虫。"""

    name = "steam_news"
    allowed_domains = ["store.steampowered.com"]

    def __init__(self, app_id: str = "730", *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.app_id = app_id

    async def start(self):
        for request in self.start_requests():
            yield request

    def start_requests(self):
        cc = self.settings.get("STEAM_CC", "cn").upper()
        lang = self.settings.get("STEAM_LANG", "schinese")
        yield scrapy.Request(
            f"https://store.steampowered.com/feeds/news/app/{self.app_id}/?cc={cc}&l={lang}",
            callback=self.parse_rss,
            meta={"app_id": self.app_id},
        )

    def parse_rss(self, response):
        import feedparser

        feed = feedparser.parse(response.text)
        for entry in feed.entries:
            published = None
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                published = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc).isoformat()
            yield NewsItem(
                platform="steam",
                platform_id=response.meta["app_id"],
                title=entry.get("title"),
                url=entry.get("link"),
                summary=entry.get("summary"),
                published_at=published,
            )
