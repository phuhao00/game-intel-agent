export type Overview = {
  platforms: { platform: string; count: number }[];
  game_count: number;
  news_count: number;
  free_count: number;
  avg_discount: number;
  top_players: {
    title: string;
    platform: string;
    player_count: number;
    captured_at: string;
  }[];
  tag_count?: number;
  as_of?: string | null;
  source?: string;
  empty?: boolean;
  message?: string | null;
};

export type NewsItem = {
  id: number;
  platform: string;
  platform_id?: string | null;
  title: string;
  summary: string | null;
  url: string | null;
  game_title: string | null;
  published_at: string | null;
  captured_at: string;
};

export type GameRow = {
  id: number;
  title: string;
  platform: string;
  price: number | null;
  original_price: number | null;
  discount_pct: number | null;
  is_free: number | null;
  score: number | null;
  review_label: string | null;
  player_count: number | null;
  store_url: string | null;
  description?: string | null;
};

export type TagItem = { tag: string; tag_type: string; count: number };

export type Prediction = {
  genre: string;
  score: number;
  game_count: number;
  avg_score: number | null;
  reason: string;
};

export type PlatformStat = {
  platform: string;
  label: string;
  game_count: number;
  avg_score: number | null;
  free_count: number;
  news_count: number;
  avg_price: number | null;
};

export type RankingCategory = { id: string; label: string };

export const RANKING_CATEGORIES: Record<string, RankingCategory[]> = {
  steam: [
    { id: "featured", label: "精选" },
    { id: "top_sellers", label: "畅销榜" },
    { id: "new", label: "新品" },
    { id: "specials", label: "特惠" },
    { id: "coming_soon", label: "即将推出" },
    { id: "wishlist", label: "愿望单" },
  ],
  epic: [
    { id: "free", label: "免费" },
    { id: "popular", label: "热门" },
  ],
  taptap: [
    { id: "hot", label: "热门" },
    { id: "played", label: "热玩" },
    { id: "new", label: "新游" },
    { id: "sell", label: "热卖" },
    { id: "reserve", label: "预约" },
  ],
  gog: [{ id: "hot", label: "趋势" }],
  xbox: [{ id: "gamepass", label: "Game Pass" }],
  psn: [
    { id: "featured", label: "精选" },
    { id: "new", label: "本月上新" },
    { id: "top", label: "热门" },
  ],
  itch: [
    { id: "featured", label: "精选" },
    { id: "new", label: "新作" },
    { id: "top", label: "高评" },
    { id: "free", label: "免费" },
  ],
};

export type RankingsMetaPlatform = {
  platform: string;
  label: string;
  has_data: boolean;
  categories: (RankingCategory & {
    has_data: boolean;
    snapshot_at: string | null;
    count: number;
  })[];
};

export type RankingsMeta = {
  platforms: RankingsMetaPlatform[];
};

export type RankingRow = {
  rank: number;
  title: string | null;
  score: number | null;
  platform: string;
  platform_id: string;
  game_id?: number | null;
  price?: number | null;
  original_price?: number | null;
  discount_pct?: number | null;
  is_free?: boolean | null;
  currency?: string | null;
  cover_url?: string | null;
  store_url?: string | null;
  review_label?: string | null;
  pending?: boolean;
};

export type CompareResult = {
  query: string;
  match_count: number;
  results: GameRow[];
  cheapest: GameRow | null;
};

export type Mover = {
  id: number;
  title: string;
  platform: string;
  min_price: number;
  max_price: number;
  delta: number;
};

export type HistoryPayload = {
  found: boolean;
  game?: GameRow & { description?: string };
  prices: { price: number; captured_at: string; discount_pct: number }[];
  ratings: { score: number; captured_at: string }[];
  players: { player_count: number; captured_at: string }[];
  tags: { tag: string; tag_type: string }[];
};

export type PlatformFilter =
  | "all"
  | "steam"
  | "epic"
  | "taptap"
  | "gog"
  | "xbox"
  | "psn"
  | "itch";

/** Crawl / filter platform ids (excludes "all") */
export const PLATFORM_IDS = [
  "steam",
  "epic",
  "taptap",
  "gog",
  "xbox",
  "psn",
  "itch",
] as const;
export type RangeDays = 7 | 30 | 90;

/** Cross-panel navigation payload (invest → catalog / rankings / ua / combos) */
export type ViewNavTarget = {
  view:
    | "overview"
    | "market"
    | "invest"
    | "ua"
    | "news"
    | "history"
    | "tags"
    | "combos"
    | "compare"
    | "rankings"
    | "catalog"
    | "data"
    | "industry";
  q?: string;
  tags?: string[];
};

function qs(params: Record<string, string | number | undefined | null>) {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v == null || v === "" || v === "all") continue;
    sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

function apiPath(path: string): string {
  return `${API_BASE}${path}`;
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(apiPath(path));
  if (!res.ok) throw new Error(`${res.status} ${path}`);
  return res.json() as Promise<T>;
}

export type CrawlJob = {
  id: string;
  platforms: string[];
  status: "queued" | "running" | "success" | "failed" | string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  results?: Record<string, unknown>;
  trigger?: string;
};

export type CrawlPlatformResult = {
  status?: "queued" | "running" | "done" | "failed" | string;
  ok?: boolean | null;
  error?: string;
  games_added?: number;
  items_scraped?: number;
  started_at?: string;
  finished_at?: string;
};

export type CrawlStatus = {
  db_path: string;
  schedule_enabled: boolean;
  interval_minutes: number;
  max_concurrency?: number;
  last_success_at: string | null;
  next_run_at: string | null;
  current_job: CrawlJob | null;
  last_job: CrawlJob | null;
  busy: boolean;
  itch_proxy_configured?: boolean;
  itch_proxy_hint?: string | null;
};

const API_KEY = (import.meta.env.VITE_API_KEY as string | undefined)?.trim() ?? "";

function authHeaders(extra?: Record<string, string>): Record<string, string> | undefined {
  if (!API_KEY) return extra;
  return { ...extra, "X-API-Key": API_KEY };
}

async function post<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(apiPath(path), {
    method: "POST",
    headers: authHeaders(body ? { "Content-Type": "application/json" } : undefined),
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let detail = `${res.status} ${path}`;
    try {
      const data = (await res.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

async function put<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(apiPath(path), {
    method: "PUT",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = `${res.status} ${path}`;
    try {
      const data = (await res.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

async function del<T>(path: string): Promise<T> {
  const res = await fetch(apiPath(path), {
    method: "DELETE",
    headers: authHeaders(),
  });
  if (!res.ok) {
    let detail = `${res.status} ${path}`;
    try {
      const data = (await res.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export type DbTableStat = {
  name: string;
  label: string;
  count: number;
  manageable: boolean;
};

export type DbStats = {
  db_path: string;
  size_bytes: number;
  size_human: string;
  tables: DbTableStat[];
  games_by_platform: { platform: string; count: number }[];
  news_by_platform: { platform: string; count: number }[];
  /** Sum of games_by_platform counts (should equal games table count) */
  games_platform_sum?: number;
  games_platform_ok?: boolean;
  /** True only when server has FORCE_DEMO_SEED=1 */
  demo_seed_enabled?: boolean;
  recent: Record<string, string | null>;
  manageable_tables: string[];
  table_meta: Record<
    string,
    {
      label: string;
      writable: string[];
      required: string[];
      search_cols: string[];
      platform_col: string | null;
      cascade_hint: boolean;
    }
  >;
};

export type DbTableList = {
  table: string;
  label: string;
  page: number;
  page_size: number;
  total: number;
  items: Record<string, unknown>[];
  writable: string[];
  required: string[];
};

export type DbMutateResult = {
  ok: boolean;
  item?: Record<string, unknown>;
  deleted_id?: number;
  needs_confirm?: boolean;
  message?: string;
  related?: Record<string, number>;
};

export type TagOverviewItem = {
  tag: string;
  count: number;
  tag_type?: string;
  normalized?: boolean;
};

export type TagInsight = {
  tag: string;
  query: string;
  game_count: number;
  share_pct: number;
  platforms: { platform: string; count: number }[];
  avg_score: number | null;
  price_range: { min: number | null; max: number | null; avg: number | null };
  score_distribution?: { bin?: string; bucket?: string; count: number }[];
  price_bands?: { bin?: string; bucket?: string; count: number }[];
  games: GameRow[];
  recent_news: NewsItem[];
  heat_trend: {
    day: string;
    avg_players?: number;
    avg_score?: number;
    games: number;
  }[];
  top_partners: { tag: string; count: number }[];
  rarity: string;
  insufficient?: boolean;
  meta?: { source?: string; sample_n?: number; universe_n?: number };
};

export type ComboHeatmap = {
  labels: string[];
  matrix: number[][];
  cells: { a: string; b: string; count: number }[];
  max?: number;
  sample_n?: number;
  insufficient?: boolean;
};

export type ComboItem = {
  tags: string[];
  label: string;
  count: number;
  avg_score: number | null;
  platforms: { platform: string; count: number }[];
  games: GameRow[];
  rarity: string;
  share_pct: number;
  score_distribution?: { bin?: string; bucket?: string; count: number }[];
  price_bands?: { bin?: string; bucket?: string; count: number }[];
  insufficient?: boolean;
  message?: string;
  meta?: { source?: string; sample_n?: number };
};

export type OpportunityItem = ComboItem & {
  tag_a_count: number;
  tag_b_count: number;
  expected: number;
  potential_score: number;
  rationale: string;
  llm_enhanced?: boolean;
};

export type MultiComboItem = ComboItem & {
  size: number;
  game_count: number;
  price_band?: string | null;
  sample_games?: GameRow[];
  confidence?: string;
  rationale?: string;
  potential_score?: number;
  expected?: number;
  tag_counts?: Record<string, number>;
};

export type MultiComboResponse = {
  combos: MultiComboItem[];
  size: number;
  total_combos: number;
  min_count: number;
  game_universe: number;
  top_hot: MultiComboItem[];
  top_scarce: MultiComboItem[];
  insufficient?: boolean;
  confidence?: string;
  meta?: { source?: string; sample_n?: number; combo_n?: number };
};

export type ComboIdea = {
  id: number;
  title: string;
  tags_csv: string;
  tags: string[];
  rationale: string | null;
  source: string;
  score_hint: number | null;
  created_at: string;
  updated_at: string;
};

export type InvestHeroCard = {
  icon: string;
  title: string;
  summary: string;
  meaning: string;
  confidence: "high" | "medium" | "low" | string;
  sample_count: number;
};

export type InvestTrack = {
  label: string;
  tags: string[];
  plain_name: string;
  subtitle: string;
  meaning: string;
  heat: {
    game_count: number;
    related_tags_total: number;
    new_30d: number;
    news_mentions: number;
    bar_pct: number;
  };
  competition: {
    level: string;
    color: "green" | "yellow" | "red" | string;
    game_count: number;
  };
  avg_score: number | null;
  price_bands: { bin: string; count: number }[];
  verdict: string;
  verdict_reason: string;
  signal: string;
  sample_count: number;
  confidence: "high" | "medium" | "low" | string;
  insufficient: boolean;
  games: {
    id?: number;
    title?: string;
    platform?: string;
    score?: number | null;
    store_url?: string | null;
    price?: number | null;
    is_free?: number | null;
  }[];
};

export type InvestSummary = {
  as_of: string;
  last_crawl_at?: string | null;
  source?: string;
  meaning?: string;
  empty: boolean;
  message: string | null;
  guidance?: {
    level: "empty" | "thin" | "partial" | string;
    title: string;
    hint: string;
    actions?: string[];
  } | null;
  sample: { games: number; games_with_rating?: number; tracks?: number };
  hero_cards: InvestHeroCard[];
  tracks: InvestTrack[];
  why_now_summary: {
    meaning: string;
    timeline: {
      day: string;
      icon: string;
      label: string;
      title: string;
      detail: string;
    }[];
    taptap_note?: string;
    news_by_day: { day: string; n: number }[];
  } | null;
  risk_notes: string[];
};

export type InvestPick = {
  id: number;
  title: string;
  platform: string;
  store_url?: string | null;
  score?: number | null;
  price?: number | null;
  is_free?: number | null;
  discount_pct?: number | null;
  tags: string[];
  why_here: string;
  pick_type: string;
  confidence: string;
  competition_count?: number;
  platform_n?: number;
  platforms?: string;
  created_at?: string;
};

export type InvestPicks = {
  empty: boolean;
  message: string | null;
  sort: string;
  filters: { id: string; label: string }[];
  items: InvestPick[];
  as_of: string;
};

export type InvestDashboard = {
  as_of: string;
  source: string;
  audience?: string;
  subtitle?: string;
  sample: {
    games: number;
    tags: number;
    games_with_rating: number;
    price_snapshots: number;
    news: number;
    rankings: number;
    latest_game_at: string | null;
    latest_price_at: string | null;
    latest_ranking_at: string | null;
  };
  sufficiency: {
    games: boolean;
    prices: boolean;
    scores: boolean;
    scatter: boolean;
    price_trend: boolean;
    tags: boolean;
    opportunities?: boolean;
    competition?: boolean;
    why_now?: boolean;
    traction?: boolean;
  };
  platforms: {
    platform: string;
    label: string;
    game_count: number;
    news_count: number;
    ranking_count: number;
    avg_score: number | null;
    avg_price: number | null;
  }[];
  price_histogram: { bin: string; count: number }[];
  discount_histogram: { bin: string; count: number }[];
  score_histogram: { bin: string; count: number }[];
  score_price_scatter: {
    id: number;
    title: string;
    platform: string;
    price: number;
    score: number;
  }[];
  value_picks: {
    id: number;
    title: string;
    platform: string;
    price: number;
    score: number;
  }[];
  price_trend: { day: string; avg_price: number; n: number }[];
  epic_free: {
    id: number;
    title: string;
    store_url: string | null;
    platform: string;
    price: number | null;
    original_price: number | null;
    discount_pct: number | null;
    captured_at: string;
  }[];
  taptap_rankings: {
    category: string;
    snapshot_at: string | null;
    prev_snapshot_at: string | null;
    items: {
      rank: number;
      platform_id: string;
      title: string;
      score: number | null;
      prev_rank: number | null;
      rank_delta: number | null;
      is_new: boolean;
    }[];
    note: string;
    n: number;
  };
  opportunity_matrix?: {
    label: string;
    tags: string[];
    demand: number;
    scarcity: number;
    combo_count: number;
    potential_score: number | null;
    avg_score: number | null;
    rationale: string;
    quadrant: string;
  }[];
  competition?: {
    label: string;
    tags: string[];
    count: number;
    density: string;
    avg_score: number | null;
    platforms: Record<string, number>;
    price_bands: { bin: string; count: number }[];
    score_bands: { bin: string; count: number }[];
    share_pct?: number;
    games: { id?: number; title?: string; platform?: string; score?: number | null }[];
  }[];
  why_now?: {
    events: {
      day: string;
      kind: string;
      title: string;
      detail: string;
      weight: number;
    }[];
    news_by_day: { day: string; n: number }[];
    note: string;
    n: number;
  };
  traction?: {
    items: {
      kind: string;
      title: string;
      value: number | string | null;
      unit: string;
      platform?: string | null;
      captured_at?: string | null;
      limit: string;
    }[];
    steam_online: {
      id: number;
      title: string;
      platform: string;
      player_count: number;
      captured_at: string;
    }[];
    taptap_hot: {
      rank: number;
      title: string;
      score: number | null;
      rank_delta?: number | null;
      is_new?: boolean;
    }[];
    cross_platform: {
      title: string;
      platform_n: number;
      platforms: string;
    }[];
    note: string;
    n: number;
  };
  track_cards?: {
    label: string;
    tags: string[];
    signal: string;
    combo_count: number;
    potential_score: number | null;
    avg_score: number | null;
    density: string;
    rationale: string;
    platforms: Record<string, number>;
    games: { title?: string; platform?: string; score?: number | null }[];
  }[];
  opportunity_meta?: {
    note?: string;
    confidence?: string;
    insufficient?: boolean;
    llm?: string;
    sample_n?: number;
  };
  risk_notes: string[];
  empty: boolean;
  message: string | null;
};

export type MarketQuadrantId = "opportunity" | "red_sea" | "niche" | "ebb";

export type MarketGenre = {
  tag: string;
  plain: string;
  subtitle: string;
  game_count: number;
  share_pct: number;
  avg_score: number | null;
  rated_n: number;
  avg_price: number | null;
  free_share_pct: number;
  players_online: number;
  news_mentions: number;
  new_30d: number;
  ranking_hits: number;
  platforms: Record<string, number>;
  top_games: {
    id: number;
    title: string;
    platform: string;
    score: number | null;
    price: number | null;
    is_free: number | null;
    store_url: string | null;
  }[];
  supply_index: number;
  demand_index: number;
  quality_index: number | null;
  opportunity_score: number;
  quadrant: MarketQuadrantId | string;
  quadrant_label: string;
  verdict: string;
  verdict_reason: string;
  confidence: "high" | "medium" | "low" | string;
  insufficient: boolean;
};

export type MarketRoleAdvice = { title: string; actions: string[] };

export type MarketMap = {
  as_of: string | null;
  empty: boolean;
  message: string | null;
  sample: {
    games: number;
    genres: number;
    news_30d?: number;
    ranked_games_14d?: number;
  };
  signals_available?: Record<string, boolean>;
  headline?: string;
  genres: MarketGenre[];
  quadrants: Record<string, { label: string; hint: string }>;
  roles: Partial<Record<"investor" | "developer" | "planner", MarketRoleAdvice>>;
  risk_notes: string[];
  source?: string;
};

export type InvestThesis = {
  empty: boolean;
  message: string | null;
  mode: string;
  llm?: string;
  focus?: string;
  stats?: Record<string, unknown>;
  thesis: string | null;
  disclaimer?: string;
};

export type UaPlatform = {
  id: string;
  name: string;
  regions: string[];
  genres: string[];
  bid_modes: string[];
  summary: string;
};

export type UaTrend = {
  id: string;
  title: string;
  detail: string;
};

export type UaRecommendation = {
  platform_id: string;
  name: string;
  priority: number;
  match_score: number;
  bid_modes: string[];
  regions: string[];
  reason: string;
};

export type UaNewsItem = NewsItem;

export type UaStatus = {
  schedule_enabled: boolean;
  interval_hours: number;
  last_success_at: string | null;
  next_run_at: string | null;
  current_job: CrawlJob | null;
  last_job: CrawlJob | null;
  busy: boolean;
};

export type IndustryNewsItem = {
  id: number;
  category: string;
  title: string;
  url: string | null;
  summary: string | null;
  published_at: string | null;
  captured_at: string;
  title_zh?: string | null;
  summary_zh?: string | null;
  analysis_zh?: string | null;
  tags?: string[];
  entities?: string[];
  translation_status?: "pending" | "done" | "failed" | "skipped";
  display_title?: string;
  display_summary?: string | null;
};

export type IndustryDigestItem = {
  digest_date: string;
  category: string;
  summary_zh: string | null;
  highlights: { news_id: number; title: string; url: string | null; analysis: string | null }[];
  item_count: number;
  created_at: string;
};

export type IndustryAnalysis = {
  days: number;
  total: number;
  counts: Record<string, number>;
  enriched_done: number;
  brief_zh: string;
  llm: string;
};

export type IndustryEnrichStatus = {
  enabled: boolean;
  has_api_key: boolean;
  model?: string;
  busy: boolean;
  translation_stats?: {
    total: number;
    pending: number;
    done: number;
    failed: number;
    skipped: number;
    none: number;
  };
  last_job: CrawlJob | null;
  current_job: CrawlJob | null;
};

export type IndustryPulse = {
  days: number;
  counts: Record<string, number>;
  highlights: Record<string, { title: string; url: string | null; summary: string | null; published_at: string | null; captured_at: string }[]>;
  hot_keywords: { term: string; count: number }[];
  total: number;
  as_of: string | null;
};

export type IndustryCompanyItem = {
  title: string;
  url: string | null;
  summary: string | null;
  published_at: string | null;
  captured_at: string;
  platform_id: string;
  entities: string[];
};

export type IndustryStatus = {
  schedule_enabled: boolean;
  interval_hours: number;
  last_success_at: string | null;
  next_run_at: string | null;
  current_job: CrawlJob | null;
  last_job: CrawlJob | null;
  busy: boolean;
};

export const INDUSTRY_CATEGORIES: { id: string; label: string }[] = [
  { id: "producer", label: "制作人动向" },
  { id: "direction", label: "方向实验" },
  { id: "company", label: "公司战略" },
  { id: "general", label: "综合" },
];

export const api = {
  overview: () => get<Overview>("/api/overview"),
  marketMap: (limit = 24) => get<MarketMap>(`/api/market/map${qs({ limit })}`),
  investDashboard: () => get<InvestDashboard>("/api/invest/dashboard"),
  investSummary: () => get<InvestSummary>("/api/invest/summary"),
  investPicks: (sort = "opportunity", limit = 24) =>
    get<InvestPicks>(`/api/invest/picks${qs({ sort, limit })}`),
  investThesis: (tags?: string[]) =>
    get<InvestThesis>(
      `/api/invest/thesis${qs({ tags: tags?.length ? tags.join(",") : undefined })}`,
    ),
  news: (opts: { limit?: number; platform?: string } = {}) =>
    get<{ items: NewsItem[] }>(`/api/news${qs({ limit: opts.limit ?? 24, platform: opts.platform })}`),
  games: (opts: { platform?: string; q?: string; limit?: number } = {}) =>
    get<{ games: GameRow[] }>(
      `/api/games${qs({ platform: opts.platform, q: opts.q, limit: opts.limit ?? 60 })}`,
    ),
  tags: () => get<{ items: TagItem[]; by_type: Record<string, TagItem[]> }>("/api/tags"),
  predict: () => get<{ predictions: Prediction[]; note: string }>("/api/trends/predict"),
  platforms: () =>
    get<{
      platforms: PlatformStat[];
      cross_price_series: { title: string; platform: string; day: string; price: number }[];
    }>("/api/platforms/stats"),
  rankings: (platform = "steam", category = "top_sellers", limit = 20) =>
    get<{
      rankings: RankingRow[];
      snapshot_at: string | null;
      category: string;
      platform: string;
    }>(`/api/rankings${qs({ platform, category, limit })}`),
  rankingsMeta: () => get<RankingsMeta>("/api/rankings/meta"),
  compare: (title: string) => get<CompareResult>(`/api/compare${qs({ title })}`),
  movers: () => get<{ movers: Mover[] }>("/api/price-movers"),
  history: (id: number, days: number = 30) =>
    get<HistoryPayload>(`/api/games/${id}/history${qs({ days })}`),
  crawlStatus: () => get<CrawlStatus>("/api/crawl/status"),
  crawlAll: (wait = false) =>
    post<{ job: CrawlJob; async: boolean }>(`/api/crawl${qs({ wait: wait ? "true" : "false" })}`),
  crawlPlatform: (platform: string, wait = false) =>
    post<{ job: CrawlJob; async: boolean }>(
      `/api/crawl/${platform}${qs({ wait: wait ? "true" : "false" })}`,
    ),
  updateSchedule: (body: { enabled?: boolean; interval_minutes?: number }) =>
    put<CrawlStatus>("/api/crawl/schedule", body),
  dbStats: () => get<DbStats>("/api/db/stats"),
  dbTableList: (opts: {
    table: string;
    page?: number;
    page_size?: number;
    q?: string;
    platform?: string;
  }) =>
    get<DbTableList>(
      `/api/db/tables/${opts.table}${qs({
        page: opts.page ?? 1,
        page_size: opts.page_size ?? 20,
        q: opts.q,
        platform: opts.platform,
      })}`,
    ),
  dbCreate: (table: string, data: Record<string, unknown>) =>
    post<DbMutateResult>(`/api/db/tables/${table}`, { data }),
  dbUpdate: (table: string, id: number, data: Record<string, unknown>) =>
    put<DbMutateResult>(`/api/db/tables/${table}/${id}`, { data }),
  dbDelete: (table: string, id: number, confirmCascade = false) =>
    del<DbMutateResult>(
      `/api/db/tables/${table}/${id}${qs({
        confirm_cascade: confirmCascade ? "true" : undefined,
      })}`,
    ),
  dbBatchDelete: (table: string, ids: number[], confirmCascade = false) =>
    post<{
      ok: boolean;
      deleted: number;
      blocked: DbMutateResult[];
      results: DbMutateResult[];
    }>(`/api/db/tables/${table}/batch-delete`, {
      ids,
      confirm_cascade: confirmCascade,
    }),
  dbSeed: (force = false) =>
    post<{ seeded: boolean; message?: string }>(`/api/db/seed${qs({ force: force ? "true" : "false" })}`),
  dbCleanupJunkTags: () =>
    post<{
      ok: boolean;
      before: number;
      after: number;
      deleted: number;
      distinct_junk: number;
      message: string;
      top_deleted: { tag: string; deleted: number }[];
    }>("/api/db/cleanup-junk-tags"),
  dbTruncate: (table: string, confirm = false) =>
    post<{ ok: boolean; table: string; deleted: number }>(
      `/api/db/tables/${table}/truncate${qs({ confirm: confirm ? "true" : "false" })}`,
    ),

  // Type Lab / combos
  tagsOverview: (opts: { tag_type?: string; limit?: number } = {}) =>
    get<{
      items: TagOverviewItem[];
      by_type: Record<string, TagOverviewItem[]>;
      total_distinct: number;
      note: string;
      empty?: boolean;
      message?: string | null;
      game_universe?: number;
      source?: string;
      as_of?: string | null;
    }>(`/api/tags/overview${qs({ tag_type: opts.tag_type, limit: opts.limit })}`),
  tagInsight: (tag: string) => get<TagInsight>(`/api/tags/${encodeURIComponent(tag)}/insight`),
  combos: (opts: { min_count?: number; limit?: number } = {}) =>
    get<{
      combos: ComboItem[];
      total_pairs: number;
      min_count: number;
      game_universe: number;
      heatmap?: ComboHeatmap;
      insufficient?: boolean;
      empty?: boolean;
      message?: string | null;
      meta?: { source?: string; sample_n?: number };
    }>(`/api/combos${qs({ min_count: opts.min_count, limit: opts.limit })}`),
  comboQuery: (tags: string[]) =>
    get<ComboItem & { ok: boolean; message?: string; exists?: boolean; pair_breakdown?: unknown }>(
      `/api/combos/query${qs({ tags: tags.join(",") })}`,
    ),
  comboOpportunities: (opts: { limit?: number; min_single?: number } = {}) =>
    get<{
      opportunities: OpportunityItem[];
      note: string;
      llm: string | null;
      insufficient?: boolean;
      empty?: boolean;
      message?: string | null;
      confidence?: string;
      meta?: { sample_n?: number };
    }>(`/api/combos/opportunities${qs({ limit: opts.limit, min_single: opts.min_single })}`),
  multiCombos: (opts: { size?: 3 | 4; min_count?: number; limit?: number } = {}) =>
    get<MultiComboResponse>(
      `/api/combos/multi${qs({
        size: opts.size ?? 3,
        min_count: opts.min_count,
        limit: opts.limit,
      })}`,
    ),
  multiComboQuery: (tags: string[]) =>
    get<
      MultiComboItem & {
        ok: boolean;
        message?: string;
        exists?: boolean;
        pair_breakdown?: unknown;
      }
    >(`/api/combos/multi/query${qs({ tags: tags.join(",") })}`),
  comboIdeas: () => get<{ ideas: ComboIdea[] }>("/api/combos/ideas"),
  createComboIdea: (body: {
    title?: string;
    tags: string[];
    rationale?: string;
    source?: string;
    score_hint?: number;
  }) => post<{ ok: boolean; idea: ComboIdea }>("/api/combos/ideas", body),
  deleteComboIdea: (id: number) => del<{ ok: boolean; deleted_id: number }>(`/api/combos/ideas/${id}`),

  // UA Intelligence (买量情报)
  uaPlatforms: () =>
    get<{
      platforms: UaPlatform[];
      updated_at?: string;
      disclaimer: string;
      source: string;
    }>("/api/ua/platforms"),
  uaTrends: () =>
    get<{
      period: string;
      disclaimer: string;
      trends: UaTrend[];
      ua_news_count: number;
      source: string;
    }>("/api/ua/trends"),
  uaRecommendations: (tags?: string[]) =>
    get<{
      tags: string[];
      recommendations: UaRecommendation[];
      bid_mode_distribution: { mode: string; count: number }[];
      disclaimer: string;
      source: string;
    }>(`/api/ua/recommendations${qs({ tags: tags?.length ? tags.join(",") : undefined })}`),
  uaNews: (limit = 30) =>
    get<{ items: UaNewsItem[]; platform_filter: string; source: string }>(
      `/api/ua/news${qs({ limit })}`,
    ),
  uaRefresh: (wait = false) =>
    post<{ job: CrawlJob; async: boolean; status_url: string }>(
      `/api/ua/refresh${qs({ wait: wait ? "true" : "false" })}`,
    ),
  uaStatus: () => get<UaStatus>("/api/ua/status"),

  // Industry intelligence (行业情报)
  industryMeta: () =>
    get<{
      categories: Record<string, string>;
      feed_count: number;
      disclaimer: string;
      source: string;
    }>("/api/industry/meta"),
  industryNews: (opts: { category?: string; q?: string; days?: number; limit?: number } = {}) =>
    get<{ items: IndustryNewsItem[]; total: number; category: string; days: number; q?: string | null }>(
      `/api/industry/news${qs({
        category: opts.category,
        q: opts.q,
        days: opts.days ?? 30,
        limit: opts.limit ?? 50,
      })}`,
    ),
  industryPulse: (days = 14) => get<IndustryPulse>(`/api/industry/pulse${qs({ days })}`),
  industryCompanies: (limit = 30) =>
    get<{ items: IndustryCompanyItem[]; entity_pool_size: number }>(
      `/api/industry/companies${qs({ limit })}`,
    ),
  industryRefresh: (wait = false) =>
    post<{ job: CrawlJob; async: boolean; status_url: string }>(
      `/api/industry/refresh${qs({ wait: wait ? "true" : "false" })}`,
    ),
  industryStatus: () => get<IndustryStatus>("/api/industry/status"),
  industryDigest: (opts: { date?: string; category?: string } = {}) =>
    get<{ digest_date: string; category: string; items: IndustryDigestItem[] }>(
      `/api/industry/digest${qs({ date: opts.date, category: opts.category })}`,
    ),
  industryAnalysis: (days = 7) =>
    get<IndustryAnalysis>(`/api/industry/analysis${qs({ days })}`),
  industryEnrich: (
    wait = false,
    opts: { limit?: number; retryFailed?: boolean; processAll?: boolean } = {},
  ) =>
    post<{ job: CrawlJob; async: boolean; status_url: string }>(
      `/api/industry/enrich${qs({
        wait: wait ? "true" : "false",
        limit: opts.limit,
        retry_failed: opts.retryFailed ? "true" : undefined,
        process_all: opts.processAll ? "true" : undefined,
      })}`,
    ),
  industryEnrichStatus: () => get<IndustryEnrichStatus>("/api/industry/enrich/status"),
};

export const PLATFORM_COLORS: Record<string, string> = {
  steam: "#66c0f4",
  epic: "#e8e8e8",
  taptap: "#16c5a3",
  gog: "#c272d5",
  xbox: "#107c10",
  psn: "#003087",
  itch: "#fa5c5c",
};

export const PLATFORM_NAMES: Record<string, string> = {
  steam: "Steam",
  epic: "Epic",
  taptap: "TapTap",
  gog: "GOG",
  xbox: "Xbox",
  psn: "PlayStation",
  itch: "itch.io",
};

export function formatPrice(price: number | null | undefined, isFree?: number | null) {
  if (isFree) return "免费";
  if (price == null) return "—";
  return `¥${price}`;
}

export function shortDate(iso: string | null | undefined) {
  if (!iso) return "";
  // show date + time when available
  if (iso.length >= 16) return `${iso.slice(0, 10)} ${iso.slice(11, 16)}`;
  return iso.slice(0, 10);
}

export const shortDateTime = shortDate;
