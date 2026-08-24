"""Scrapy pipelines: normalize + quality filter + SQLite persistence."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from itemadapter import ItemAdapter
from scrapy import Spider
from scrapy.exceptions import DropItem


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


_NON_GAME_MARKERS = {
    "dlc",
    "soundtrack",
    "ost",
    "demo",
    "trailer",
    "video",
    "mod",
    "wallpaper",
    "add-on",
    "addon",
    "add-ons",
    "bundle",
    "season pass",
    "avatar",
}


class NormalizePipeline:
    """Fill defaults and coerce list fields."""

    def process_item(self, item, spider: Spider):
        adapter = ItemAdapter(item)
        if "captured_at" in adapter.field_names() and not adapter.get("captured_at"):
            adapter["captured_at"] = _utc_now()
        for field in ("tags", "genres", "categories"):
            if field in adapter.field_names() and adapter.get(field) is None:
                adapter[field] = []
        return item


class QualityFilterPipeline:
    """Drop empty/short titles, obvious non-games, and configurable blacklist."""

    def __init__(self, min_title_len: int = 2, blacklist: list[str] | None = None):
        self.min_title_len = max(1, int(min_title_len))
        self.blacklist = {b.strip().lower() for b in (blacklist or []) if b.strip()}

    @classmethod
    def from_crawler(cls, crawler):
        raw = crawler.settings.get("CRAWL_TITLE_BLACKLIST") or os.environ.get(
            "CRAWL_TITLE_BLACKLIST", "test,untitled,unknown,n/a,null,placeholder"
        )
        blacklist = [x.strip() for x in str(raw).split(",") if x.strip()]
        min_len = int(
            crawler.settings.get("CRAWL_MIN_TITLE_LEN")
            or os.environ.get("CRAWL_MIN_TITLE_LEN", "2")
        )
        return cls(min_title_len=min_len, blacklist=blacklist)

    def process_item(self, item, spider: Spider):
        adapter = ItemAdapter(item)
        item_type = type(item).__name__
        if item_type not in {"GameItem", "RankingItem"}:
            return item

        title = (adapter.get("title") or "").strip()
        if not title:
            raise DropItem(f"empty title dropped ({item_type})")
        if len(title) < self.min_title_len:
            raise DropItem(f"short title dropped: {title!r}")
        lower = title.lower()
        if lower in self.blacklist:
            raise DropItem(f"blacklisted title: {title!r}")

        # Non-game type signals from categories / content type / title suffix
        cats = []
        for field in ("categories", "tags", "genres"):
            if field in adapter.field_names():
                cats.extend(str(x).lower() for x in (adapter.get(field) or []))
        extra = adapter.get("extra") if "extra" in adapter.field_names() else None
        if isinstance(extra, dict):
            for key in ("content_type", "game_contentType", "type"):
                if extra.get(key):
                    cats.append(str(extra[key]).lower())

        for marker in _NON_GAME_MARKERS:
            if marker in cats:
                raise DropItem(f"non-game type dropped ({marker}): {title!r}")
            if re.search(rf"\b{re.escape(marker)}\b", lower):
                # Title containing "Demo" / "Soundtrack" etc.
                if marker in {"demo", "soundtrack", "ost", "trailer", "wallpaper", "avatar"}:
                    raise DropItem(f"non-game title dropped ({marker}): {title!r}")

        return item


class SqlitePipeline:
    """Persist items into the unified schema."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn: sqlite3.Connection | None = None

    @classmethod
    def from_crawler(cls, crawler):
        return cls(db_path=crawler.settings.get("DATABASE_PATH", "data/game_intel.db"))

    def open_spider(self, spider: Spider):
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, timeout=60.0)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=60000")
        self.conn.execute("PRAGMA foreign_keys = ON")
        schema = Path(__file__).resolve().parent.parent / "db" / "schema.sql"
        self.conn.executescript(schema.read_text(encoding="utf-8"))
        # One timestamp per spider run so ranking rows form a single API snapshot.
        self.ranking_snapshot_at = _utc_now()
        # Expand platform CHECK on existing DBs (CREATE IF NOT EXISTS won't)
        try:
            from api.db import migrate_games_platform_check

            migrate_games_platform_check(self.conn)
        except Exception as exc:  # pragma: no cover — keep crawl alive
            spider.logger.warning("platform CHECK migrate skipped: %s", exc)
        self.conn.commit()

    def close_spider(self, spider: Spider):
        if self.conn:
            self.conn.close()

    def _upsert_game(self, adapter: ItemAdapter) -> int:
        assert self.conn is not None
        now = _utc_now()
        cur = self.conn.execute(
            """
            INSERT INTO games (title, platform, platform_id, slug, developer, publisher,
                               release_date, description, cover_url, store_url, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(platform, platform_id) DO UPDATE SET
                title=excluded.title, slug=excluded.slug, developer=excluded.developer,
                publisher=excluded.publisher, release_date=excluded.release_date,
                description=excluded.description, cover_url=excluded.cover_url,
                store_url=excluded.store_url, updated_at=excluded.updated_at
            """,
            (
                adapter.get("title"),
                adapter.get("platform"),
                str(adapter.get("platform_id")),
                adapter.get("slug"),
                adapter.get("developer"),
                adapter.get("publisher"),
                adapter.get("release_date"),
                adapter.get("description"),
                adapter.get("cover_url"),
                adapter.get("store_url"),
                now,
            ),
        )
        self.conn.commit()
        row = self.conn.execute(
            "SELECT id FROM games WHERE platform=? AND platform_id=?",
            (adapter.get("platform"), str(adapter.get("platform_id"))),
        ).fetchone()
        game_id = row[0]

        for tag_type, values in (
            ("tag", adapter.get("tags") or []),
            ("genre", adapter.get("genres") or []),
            ("category", adapter.get("categories") or []),
        ):
            for tag in values:
                cleaned = str(tag).strip()
                if not cleaned:
                    continue
                # Never persist platform/feature junk (pollutes invest tracks & tag charts)
                try:
                    from api.combos import is_junk_tag

                    if is_junk_tag(cleaned):
                        continue
                except Exception:
                    pass
                self.conn.execute(
                    "INSERT OR IGNORE INTO tags (game_id, tag, tag_type) VALUES (?, ?, ?)",
                    (game_id, cleaned, tag_type),
                )
        self.conn.commit()
        return game_id

    def _game_id(self, platform: str, platform_id: str) -> int | None:
        assert self.conn is not None
        row = self.conn.execute(
            "SELECT id FROM games WHERE platform=? AND platform_id=?",
            (platform, str(platform_id)),
        ).fetchone()
        return row[0] if row else None

    def _ensure_game_from_ranking(
        self,
        platform: str,
        platform_id: str,
        title: str | None,
        store_url: str | None = None,
        cover_url: str | None = None,
    ) -> int | None:
        """Upsert a minimal games row so rankings always link to game_id when possible."""
        assert self.conn is not None
        if not platform or not platform_id:
            return None
        existing = self._game_id(platform, platform_id)
        if existing:
            return existing
        if not title:
            return None
        now = _utc_now()
        self.conn.execute(
            """
            INSERT INTO games (title, platform, platform_id, cover_url, store_url, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(platform, platform_id) DO UPDATE SET
                title=COALESCE(excluded.title, games.title),
                cover_url=COALESCE(excluded.cover_url, games.cover_url),
                store_url=COALESCE(excluded.store_url, games.store_url),
                updated_at=excluded.updated_at
            """,
            (title, platform, str(platform_id), cover_url, store_url, now),
        )
        self.conn.commit()
        return self._game_id(platform, platform_id)

    def process_item(self, item, spider: Spider):
        assert self.conn is not None
        adapter = ItemAdapter(item)
        item_type = type(item).__name__

        if item_type == "GameItem":
            self._upsert_game(adapter)
            return item

        platform = adapter.get("platform")
        platform_id = str(adapter.get("platform_id", ""))
        game_id = self._game_id(platform, platform_id)

        if item_type == "PriceSnapshotItem":
            if not game_id:
                raise DropItem(f"game not found: {platform}/{platform_id}")
            self.conn.execute(
                """INSERT INTO price_snapshots
                   (game_id, price, original_price, discount_pct, currency, is_free, captured_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    game_id,
                    adapter.get("price"),
                    adapter.get("original_price"),
                    adapter.get("discount_pct") or 0,
                    adapter.get("currency") or "CNY",
                    1 if adapter.get("is_free") else 0,
                    adapter.get("captured_at"),
                ),
            )
        elif item_type == "RatingItem":
            if not game_id:
                raise DropItem(f"game not found: {platform}/{platform_id}")
            score = adapter.get("score")
            max_score = adapter.get("max_score") or 10
            try:
                max_f = float(max_score) if max_score is not None else 10.0
            except (TypeError, ValueError):
                max_f = 10.0
            # Normalize all store ratings to a 0–10 scale for invest / combo dashboards
            try:
                score_f = float(score) if score is not None else None
            except (TypeError, ValueError):
                score_f = None
            if score_f is not None and max_f > 0 and abs(max_f - 10.0) > 0.01:
                score_f = score_f * 10.0 / max_f
                max_f = 10.0
            self.conn.execute(
                """INSERT INTO ratings
                   (game_id, score, max_score, review_count, review_label, source, captured_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    game_id,
                    score_f,
                    max_f,
                    adapter.get("review_count"),
                    adapter.get("review_label"),
                    adapter.get("source"),
                    adapter.get("captured_at"),
                ),
            )
        elif item_type == "PlayerStatItem":
            if not game_id:
                raise DropItem(f"game not found: {platform}/{platform_id}")
            self.conn.execute(
                "INSERT INTO player_stats (game_id, player_count, source, captured_at) VALUES (?, ?, ?, ?)",
                (game_id, adapter.get("player_count"), adapter.get("source"), adapter.get("captured_at")),
            )
        elif item_type == "NewsItem":
            url = adapter.get("url")
            title = adapter.get("title")
            if url:
                existing = self.conn.execute(
                    "SELECT id FROM news_items WHERE url = ?", (url,)
                ).fetchone()
            else:
                existing = self.conn.execute(
                    """SELECT id FROM news_items
                       WHERE platform=? AND IFNULL(platform_id,'')=? AND title=?""",
                    (platform, platform_id or "", title),
                ).fetchone()
            if existing:
                self.conn.execute(
                    """UPDATE news_items SET
                           game_id=?, platform=?, platform_id=?, title=?, url=?,
                           summary=?, published_at=?, captured_at=?
                       WHERE id=?""",
                    (
                        game_id,
                        platform,
                        platform_id,
                        title,
                        url,
                        adapter.get("summary"),
                        adapter.get("published_at"),
                        adapter.get("captured_at"),
                        existing[0],
                    ),
                )
            else:
                self.conn.execute(
                    """INSERT INTO news_items
                       (game_id, platform, platform_id, title, url, summary, published_at, captured_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        game_id,
                        platform,
                        platform_id,
                        title,
                        url,
                        adapter.get("summary"),
                        adapter.get("published_at"),
                        adapter.get("captured_at"),
                    ),
                )
        elif item_type == "RankingItem":
            extra = adapter.get("extra") or {}
            title = adapter.get("title")
            store_url = extra.get("store_url")
            cover_url = extra.get("cover_url")
            game_id = game_id or self._ensure_game_from_ranking(
                platform, platform_id, title, store_url=store_url, cover_url=cover_url
            )
            captured_at = getattr(self, "ranking_snapshot_at", None) or adapter.get("captured_at")
            self.conn.execute(
                """INSERT INTO rankings
                   (platform, category, rank, game_id, platform_id, title, score, extra_json, captured_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    platform,
                    adapter.get("category"),
                    adapter.get("rank"),
                    game_id,
                    platform_id,
                    title,
                    adapter.get("score"),
                    json.dumps(extra, ensure_ascii=False),
                    captured_at,
                ),
            )
        self.conn.commit()
        return item
