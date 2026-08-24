import scrapy


class GameItem(scrapy.Item):
    """Unified game record across Steam / Epic / TapTap."""

    platform = scrapy.Field()
    platform_id = scrapy.Field()
    title = scrapy.Field()
    slug = scrapy.Field()
    developer = scrapy.Field()
    publisher = scrapy.Field()
    release_date = scrapy.Field()
    description = scrapy.Field()
    cover_url = scrapy.Field()
    store_url = scrapy.Field()
    tags = scrapy.Field()  # list[str]
    genres = scrapy.Field()  # list[str]
    categories = scrapy.Field()  # list[str]


class PriceSnapshotItem(scrapy.Item):
    platform = scrapy.Field()
    platform_id = scrapy.Field()
    price = scrapy.Field()
    original_price = scrapy.Field()
    discount_pct = scrapy.Field()
    currency = scrapy.Field()
    is_free = scrapy.Field()
    captured_at = scrapy.Field()


class RatingItem(scrapy.Item):
    platform = scrapy.Field()
    platform_id = scrapy.Field()
    score = scrapy.Field()
    max_score = scrapy.Field()
    review_count = scrapy.Field()
    review_label = scrapy.Field()
    source = scrapy.Field()
    captured_at = scrapy.Field()


class PlayerStatItem(scrapy.Item):
    platform = scrapy.Field()
    platform_id = scrapy.Field()
    player_count = scrapy.Field()
    source = scrapy.Field()
    captured_at = scrapy.Field()


class NewsItem(scrapy.Item):
    platform = scrapy.Field()
    platform_id = scrapy.Field()
    title = scrapy.Field()
    url = scrapy.Field()
    summary = scrapy.Field()
    published_at = scrapy.Field()
    captured_at = scrapy.Field()


class RankingItem(scrapy.Item):
    platform = scrapy.Field()
    category = scrapy.Field()
    rank = scrapy.Field()
    platform_id = scrapy.Field()
    title = scrapy.Field()
    score = scrapy.Field()
    extra = scrapy.Field()  # dict: downloads, reserve_count, etc.
    captured_at = scrapy.Field()
