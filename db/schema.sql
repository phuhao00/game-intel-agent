-- game-intel-agent unified schema (SQLite / PostgreSQL compatible)

CREATE TABLE IF NOT EXISTS games (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    title           TEXT NOT NULL,
    platform        TEXT NOT NULL CHECK (platform IN ('steam', 'epic', 'taptap', 'gog', 'xbox', 'psn', 'itch')),
    platform_id     TEXT NOT NULL,
    slug            TEXT,
    developer       TEXT,
    publisher       TEXT,
    release_date    TEXT,
    description     TEXT,
    cover_url       TEXT,
    store_url       TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (platform, platform_id)
);

CREATE TABLE IF NOT EXISTS price_snapshots (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id         INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    price           REAL,
    original_price  REAL,
    discount_pct    REAL DEFAULT 0,
    currency        TEXT NOT NULL DEFAULT 'CNY',
    is_free         INTEGER NOT NULL DEFAULT 0,
    captured_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_price_game_time ON price_snapshots (game_id, captured_at DESC);

CREATE TABLE IF NOT EXISTS ratings (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id         INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    score           REAL,
    max_score       REAL DEFAULT 10,
    review_count    INTEGER,
    review_label    TEXT,
    source          TEXT NOT NULL,
    captured_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_ratings_game_time ON ratings (game_id, captured_at DESC);

CREATE TABLE IF NOT EXISTS tags (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id         INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    tag             TEXT NOT NULL,
    tag_type        TEXT NOT NULL DEFAULT 'tag' CHECK (tag_type IN ('tag', 'genre', 'category')),
    UNIQUE (game_id, tag, tag_type)
);

CREATE TABLE IF NOT EXISTS news_items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id         INTEGER REFERENCES games(id) ON DELETE SET NULL,
    platform        TEXT NOT NULL,
    platform_id     TEXT,
    title           TEXT NOT NULL,
    url             TEXT,
    summary         TEXT,
    published_at    TEXT,
    captured_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_news_url_unique
    ON news_items (url) WHERE url IS NOT NULL AND url != '';

CREATE INDEX IF NOT EXISTS idx_news_platform_time ON news_items (platform, published_at DESC);

CREATE TABLE IF NOT EXISTS player_stats (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id         INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    player_count    INTEGER,
    source          TEXT NOT NULL DEFAULT 'steam_api',
    captured_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS rankings (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    platform        TEXT NOT NULL DEFAULT 'taptap',
    category        TEXT NOT NULL,
    rank            INTEGER NOT NULL,
    game_id         INTEGER REFERENCES games(id) ON DELETE SET NULL,
    platform_id     TEXT NOT NULL,
    title           TEXT,
    score           REAL,
    extra_json      TEXT,
    captured_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_rankings_cat_time ON rankings (platform, category, captured_at DESC);

CREATE INDEX IF NOT EXISTS idx_games_platform ON games (platform);
CREATE INDEX IF NOT EXISTS idx_games_title ON games (title COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_tags_tag ON tags (tag, tag_type);
CREATE INDEX IF NOT EXISTS idx_games_updated ON games (updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_games_created ON games (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_player_game_time ON player_stats (game_id, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_price_captured ON price_snapshots (captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_news_captured ON news_items (captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_ratings_captured ON ratings (captured_at DESC);

-- Cross-platform game linking (optional manual / fuzzy match)
CREATE TABLE IF NOT EXISTS game_links (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_title TEXT NOT NULL,
    steam_id        TEXT,
    epic_namespace  TEXT,
    epic_offer_id   TEXT,
    taptap_id       TEXT,
    confidence      REAL DEFAULT 1.0,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- User-saved genre/tag combo ideas (类型实验室)
CREATE TABLE IF NOT EXISTS combo_ideas (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    title           TEXT NOT NULL,
    tags_csv        TEXT NOT NULL,
    rationale       TEXT,
    source          TEXT NOT NULL DEFAULT 'user',
    score_hint      REAL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Industry intel enrichment (translation + analysis linked to news_items)
CREATE TABLE IF NOT EXISTS industry_intel_enriched (
    news_id         INTEGER PRIMARY KEY REFERENCES news_items(id) ON DELETE CASCADE,
    title_zh        TEXT,
    summary_zh      TEXT,
    analysis_zh     TEXT,
    tags_json       TEXT,
    entities_json   TEXT,
    status          TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'done', 'failed', 'skipped')),
    enriched_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_industry_enriched_status
    ON industry_intel_enriched (status, enriched_at DESC);

-- Daily rollups per category
CREATE TABLE IF NOT EXISTS industry_daily_digest (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    digest_date     TEXT NOT NULL,
    category        TEXT NOT NULL,
    summary_zh      TEXT,
    highlights_json TEXT,
    item_count      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (digest_date, category)
);

CREATE INDEX IF NOT EXISTS idx_industry_digest_date
    ON industry_daily_digest (digest_date DESC, category);
