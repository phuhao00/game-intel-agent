"""
PlayStation Store spider — legacy chihiro JSON (verified 2026-08):

  GET https://store.playstation.com/store/api/chihiro/00_09_000/container/
      {country}/{lang}/999/{container_id}?size=&start=

公开容器示例（US/en）：
  - STORE-MSF77008-NEWTHISMONTH  本月上新 → category=new
  - STORE-MSF77008-TOPGAMES      热门 → category=top + featured（精选）

现代 GraphQL（web.np.playstation.com）需 sha256Hash 签名，本爬虫不做逆向，仅用 chihiro。
列表页常无价格；对前 N 条补拉详情拿 default_sku / star_rating。
过滤 Add-Ons / Bundles，只保留 Full Game。
"""

from __future__ import annotations

import os
from urllib.parse import urlencode

import scrapy

from crawler.items import GameItem, PriceSnapshotItem, RankingItem, RatingItem

# mode → (container_id, ranking categories to write)
_MODE_CONTAINERS: dict[str, tuple[str, tuple[str, ...]]] = {
    "new": ("STORE-MSF77008-NEWTHISMONTH", ("new",)),
    "top": ("STORE-MSF77008-TOPGAMES", ("top", "featured")),
    "topgames": ("STORE-MSF77008-TOPGAMES", ("top", "featured")),
    "featured": ("STORE-MSF77008-TOPGAMES", ("featured", "top")),
    "catalog": ("STORE-MSF77008-ALLGAMES", ("catalog",)),
}

_FULL_GAME_TYPES = {
    "full game",
    "game",
    "ps vita game",
    "ps4 game",
    "ps5 game",
}


class PsnSpider(scrapy.Spider):
    name = "psn"
    allowed_domains = ["store.playstation.com"]
    custom_settings = {
        "DOWNLOAD_DELAY": float(os.environ.get("PSN_DOWNLOAD_DELAY", "1.0")),
        "CONCURRENT_REQUESTS_PER_DOMAIN": 2,
        "ROBOTSTXT_OBEY": False,
        "HTTPERROR_ALLOWED_CODES": [204],
    }

    def __init__(
        self,
        mode: str = "all",
        limit: int = 40,
        country: str = "us",
        lang: str = "en",
        fetch_details: str = "1",
        container: str = "",
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.mode = (mode or "all").strip().lower()
        self.limit = max(1, min(int(limit), 80))
        self.country = country.lower()
        self.lang = lang.lower()
        self.fetch_details = str(fetch_details).lower() in {"1", "true", "yes"}
        self.container_override = container.strip() if container else ""

    def _plans(self) -> list[tuple[str, tuple[str, ...]]]:
        """Return list of (container_id, categories)."""
        if self.container_override:
            cats = _MODE_CONTAINERS.get(self.mode, ("", ("catalog",)))[1]
            if self.mode == "all":
                cats = ("new",)
            return [(self.container_override, cats)]
        if self.mode == "all":
            return [
                _MODE_CONTAINERS["new"],
                _MODE_CONTAINERS["top"],
            ]
        return [_MODE_CONTAINERS.get(self.mode, _MODE_CONTAINERS["new"])]

    async def start(self):
        for request in self.start_requests():
            yield request

    def start_requests(self):
        params = urlencode({"size": self.limit, "start": 0})
        for container, categories in self._plans():
            url = (
                f"https://store.playstation.com/store/api/chihiro/00_09_000/container/"
                f"{self.country}/{self.lang}/999/{container}?{params}"
            )
            yield scrapy.Request(
                url,
                callback=self.parse_container,
                meta={"categories": categories, "container": container},
                errback=self.container_errback,
            )

    def container_errback(self, failure):
        container = failure.request.meta.get("container")
        self.logger.error("PSN container failed %s: %s", container, failure.value)

    @staticmethod
    def _is_full_game(link: dict) -> bool:
        ctype = (link.get("game_contentType") or link.get("bucket") or "").strip().lower()
        if not ctype:
            # Some containers omit type; keep if name looks like a game product id
            return True
        if ctype in _FULL_GAME_TYPES:
            return True
        # Explicit junk
        if any(x in ctype for x in ("add-on", "addon", "bundle", "avatar", "theme", "video")):
            return False
        return ctype in _FULL_GAME_TYPES

    def parse_container(self, response):
        data = response.json()
        categories: tuple[str, ...] = tuple(response.meta.get("categories") or ("new",))
        rank = 0
        for link in data.get("links") or []:
            if rank >= self.limit:
                break
            if not self._is_full_game(link):
                continue
            platform_id = link.get("id")
            title = (link.get("name") or link.get("title_name") or "").strip()
            if not platform_id or not title or len(title) < 2:
                continue
            rank += 1
            content_type = link.get("game_contentType")
            cover = self._pick_image(link.get("images") or [])
            store_url = (
                f"https://store.playstation.com/{self.lang}-{self.country}/product/{platform_id}"
            )
            extra = {
                "provider": link.get("provider_name"),
                "content_type": content_type,
                "container": response.meta.get("container"),
                "store_url": store_url,
                "cover_url": cover,
            }

            for category in categories:
                yield RankingItem(
                    platform="psn",
                    category=category,
                    rank=rank,
                    platform_id=platform_id,
                    title=title,
                    score=None,
                    extra=extra,
                )

            if self.fetch_details:
                detail_url = (
                    f"https://store.playstation.com/store/api/chihiro/00_09_000/container/"
                    f"{self.country}/{self.lang}/999/{platform_id}"
                )
                yield scrapy.Request(
                    detail_url,
                    callback=self.parse_detail,
                    errback=self.detail_errback,
                    meta={
                        "platform_id": platform_id,
                        "title": title,
                        "cover": cover,
                        "store_url": store_url,
                        "provider": link.get("provider_name"),
                        "release_date": (link.get("release_date") or "")[:10] or None,
                        "content_type": content_type,
                    },
                    dont_filter=True,
                )
            else:
                yield from self._emit_basic(
                    {
                        "platform_id": platform_id,
                        "title": title,
                        "cover": cover,
                        "store_url": store_url,
                        "provider": link.get("provider_name"),
                        "release_date": (link.get("release_date") or "")[:10] or None,
                        "content_type": content_type,
                    }
                )

    def detail_errback(self, failure):
        meta = failure.request.meta
        yield from self._emit_basic(meta)

    def _emit_basic(self, meta: dict):
        yield GameItem(
            platform="psn",
            platform_id=meta["platform_id"],
            title=meta["title"],
            developer=meta.get("provider"),
            publisher=meta.get("provider"),
            release_date=meta.get("release_date"),
            cover_url=meta.get("cover"),
            store_url=meta.get("store_url"),
            categories=[meta["content_type"]] if meta.get("content_type") else ["Full Game"],
            tags=[],
            genres=[],
        )

    def parse_detail(self, response):
        meta = response.meta
        if response.status != 200 or not response.text or not response.text.strip():
            yield from self._emit_basic(meta)
            return
        try:
            data = response.json()
        except Exception:
            yield from self._emit_basic(meta)
            return

        platform_id = meta["platform_id"]
        title = data.get("name") or meta["title"]
        if not str(title or "").strip():
            return
        cover = self._pick_image(data.get("images") or []) or meta.get("cover")
        platforms = data.get("playable_platform") or []
        if isinstance(platforms, str):
            platforms = [platforms]
        content_type = data.get("game_contentType") or meta.get("content_type")
        # Platforms (PS4/PS5) are NOT genres — store as category only
        platform_cats = [str(p).strip() for p in platforms if str(p).strip()][:8]
        categories = []
        if content_type:
            categories.append(content_type)
        categories.extend(platform_cats)

        yield GameItem(
            platform="psn",
            platform_id=platform_id,
            title=title,
            slug=None,
            developer=data.get("provider_name") or meta.get("provider"),
            publisher=data.get("provider_name") or meta.get("provider"),
            release_date=(data.get("release_date") or meta.get("release_date") or "")[:10]
            or None,
            description=self._strip_html(data.get("long_desc")),
            cover_url=cover,
            store_url=meta.get("store_url"),
            categories=categories or ["Full Game"],
            tags=[],
            genres=[],
        )

        sku = data.get("default_sku") or {}
        price, currency = self._parse_display_price(sku.get("display_price"))
        if price is not None:
            yield PriceSnapshotItem(
                platform="psn",
                platform_id=platform_id,
                price=price,
                original_price=price,
                discount_pct=0,
                currency=currency,
                is_free=price == 0,
            )

        star = data.get("star_rating") or {}
        if star.get("score") is not None:
            try:
                score = float(star["score"])
            except (TypeError, ValueError):
                score = None
            if score is not None:
                total = star.get("total")
                try:
                    review_count = int(total) if total is not None else None
                except (TypeError, ValueError):
                    review_count = None
                yield RatingItem(
                    platform="psn",
                    platform_id=platform_id,
                    score=score,
                    max_score=5,
                    review_count=review_count,
                    review_label=None,
                    source="psn_chihiro",
                )

    @staticmethod
    def _pick_image(images: list) -> str | None:
        for pref in (10, 12, 13, 1):
            for img in images:
                if img.get("type") == pref and img.get("url"):
                    return img["url"]
        return images[0].get("url") if images else None

    @staticmethod
    def _parse_display_price(display: str | None) -> tuple[float | None, str]:
        if not display:
            return None, "USD"
        text = str(display).strip()
        if text.upper() in {"FREE", "免费"}:
            return 0.0, "USD"
        currency = "USD"
        if text.startswith("¥") or "CN¥" in text or "￥" in text:
            currency = "CNY"
        elif text.startswith("€"):
            currency = "EUR"
        elif text.startswith("£"):
            currency = "GBP"
        digits = "".join(ch if ch.isdigit() or ch == "." else " " for ch in text)
        parts = [p for p in digits.split() if p]
        if not parts:
            return None, currency
        try:
            return float(parts[0]), currency
        except ValueError:
            return None, currency

    @staticmethod
    def _strip_html(html: str | None) -> str | None:
        if not html:
            return None
        import re

        text = re.sub(r"<[^>]+>", " ", html)
        text = re.sub(r"\s+", " ", text).strip()
        return text[:2000] if text else None
