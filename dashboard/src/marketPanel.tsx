import { memo, useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import {
  api,
  formatPrice,
  shortDate,
  type MarketGenre,
  type MarketMap,
  type ViewNavTarget,
} from "./api";
import { EmptyState, PlatformBadge, SkeletonBlock } from "./feedback";

const TOOLTIP_STYLE = {
  background: "#0f172a",
  border: "1px solid rgba(148,163,184,0.2)",
  borderRadius: 8,
  fontSize: 12,
};
const CHART_GRID = "rgba(148,163,184,0.14)";
const CHART_AXIS = "#94a3b8";

const QUADRANT_COLORS: Record<string, string> = {
  opportunity: "#2dd4bf",
  red_sea: "#f87171",
  niche: "#94a3b8",
  ebb: "#fbbf24",
};

const ROLE_TABS = [
  { id: "investor", label: "我是投资人", icon: "💰" },
  { id: "developer", label: "我是开发者", icon: "🛠" },
  { id: "planner", label: "我是策划", icon: "📋" },
] as const;

type RoleId = (typeof ROLE_TABS)[number]["id"];

const SORTS = [
  { id: "opportunity", label: "机会分" },
  { id: "demand", label: "需求热度" },
  { id: "supply", label: "供给量" },
  { id: "quality", label: "口碑" },
] as const;

type SortId = (typeof SORTS)[number]["id"];

function sortGenres(genres: MarketGenre[], sort: SortId): MarketGenre[] {
  const list = [...genres];
  switch (sort) {
    case "demand":
      return list.sort((a, b) => b.demand_index - a.demand_index);
    case "supply":
      return list.sort((a, b) => b.game_count - a.game_count);
    case "quality":
      return list.sort((a, b) => (b.avg_score ?? -1) - (a.avg_score ?? -1));
    default:
      return list.sort((a, b) => b.opportunity_score - a.opportunity_score);
  }
}

type ScatterPayload = MarketGenre & { x: number; y: number; z: number };

function QuadrantTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: { payload: ScatterPayload }[];
}) {
  if (!active || !payload?.length) return null;
  const g = payload[0].payload;
  return (
    <div style={{ ...TOOLTIP_STYLE, padding: "8px 10px", color: "#e2e8f0" }}>
      <strong>
        {g.plain}（{g.subtitle}）
      </strong>
      <div>需求指数 {g.demand_index} · 供给指数 {g.supply_index}</div>
      <div>
        {g.game_count} 款在库{g.avg_score != null ? ` · 均分 ${g.avg_score}` : ""} · 机会分{" "}
        {g.opportunity_score}
      </div>
      <div style={{ color: QUADRANT_COLORS[g.quadrant] ?? "#94a3b8" }}>
        {g.quadrant_label} — 点击看详情
      </div>
    </div>
  );
}

/** 机会象限散点图 — memo 化避免筛选/展开操作触发重渲染 */
const QuadrantChart = memo(function QuadrantChart({
  genres,
  selectedTag,
  onPick,
}: {
  genres: MarketGenre[];
  selectedTag: string | null;
  onPick: (tag: string) => void;
}) {
  const data: ScatterPayload[] = useMemo(
    () =>
      genres.map((g) => ({
        ...g,
        x: g.supply_index,
        y: g.demand_index,
        z: Math.max(4, g.game_count),
      })),
    [genres],
  );
  return (
    <div className="chart-box quadrant-box">
      <ResponsiveContainer width="100%" height={340}>
        <ScatterChart margin={{ top: 18, right: 24, bottom: 8, left: 0 }}>
          <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
          <XAxis
            type="number"
            dataKey="x"
            domain={[0, 100]}
            stroke={CHART_AXIS}
            tick={{ fontSize: 10 }}
            label={{
              value: "供给（竞品多少）→",
              position: "insideBottomRight",
              fontSize: 11,
              fill: CHART_AXIS,
              dy: 8,
            }}
          />
          <YAxis
            type="number"
            dataKey="y"
            domain={[0, 100]}
            stroke={CHART_AXIS}
            tick={{ fontSize: 10 }}
            width={34}
            label={{
              value: "需求热度 ↑",
              position: "insideTopLeft",
              fontSize: 11,
              fill: CHART_AXIS,
              dx: 4,
            }}
          />
          <ZAxis type="number" dataKey="z" range={[60, 420]} />
          <ReferenceLine x={50} stroke="rgba(148,163,184,0.35)" strokeDasharray="4 4" />
          <ReferenceLine y={50} stroke="rgba(148,163,184,0.35)" strokeDasharray="4 4" />
          <Tooltip
            cursor={{ strokeDasharray: "3 3" }}
            content={<QuadrantTooltip />}
          />
          <Scatter
            data={data}
            onClick={(p) => {
              const tag = (p as unknown as ScatterPayload)?.tag;
              if (tag) onPick(tag);
            }}
          >
            {data.map((g) => (
              <Cell
                key={g.tag}
                fill={QUADRANT_COLORS[g.quadrant] ?? "#94a3b8"}
                fillOpacity={selectedTag && selectedTag !== g.tag ? 0.28 : 0.85}
                stroke={selectedTag === g.tag ? "#e2e8f0" : "transparent"}
                strokeWidth={1.5}
                cursor="pointer"
              />
            ))}
          </Scatter>
        </ScatterChart>
      </ResponsiveContainer>
      <div className="quadrant-legend">
        <span>
          <i style={{ background: QUADRANT_COLORS.opportunity }} /> 机会窗口（左上：需求强、竞品少）
        </span>
        <span>
          <i style={{ background: QUADRANT_COLORS.red_sea }} /> 主流红海（右上）
        </span>
        <span>
          <i style={{ background: QUADRANT_COLORS.niche }} /> 冷门待验证（左下）
        </span>
        <span>
          <i style={{ background: QUADRANT_COLORS.ebb }} /> 退潮拥挤（右下）
        </span>
      </div>
    </div>
  );
});

/** 机会分排行条形图 */
const OpportunityBars = memo(function OpportunityBars({
  genres,
  onPick,
}: {
  genres: MarketGenre[];
  onPick: (tag: string) => void;
}) {
  const data = useMemo(
    () =>
      [...genres]
        .sort((a, b) => b.opportunity_score - a.opportunity_score)
        .slice(0, 12)
        .map((g) => ({ ...g, name: g.subtitle || g.tag })),
    [genres],
  );
  return (
    <div className="chart-box h-320">
      <ResponsiveContainer width="100%" height={300}>
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 26, bottom: 4, left: 8 }}>
          <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" horizontal={false} />
          <XAxis type="number" stroke={CHART_AXIS} tick={{ fontSize: 10 }} domain={[0, 100]} />
          <YAxis
            type="category"
            dataKey="name"
            stroke={CHART_AXIS}
            tick={{ fontSize: 11 }}
            width={96}
          />
          <Tooltip
            contentStyle={TOOLTIP_STYLE}
            formatter={(v: number) => [v, "机会分"]}
            labelFormatter={(l) => `品类：${l}`}
          />
          <Bar
            dataKey="opportunity_score"
            radius={[0, 4, 4, 0]}
            onClick={(p) => {
              const tag = (p as unknown as MarketGenre)?.tag;
              if (tag) onPick(tag);
            }}
          >
            {data.map((g) => (
              <Cell
                key={g.tag}
                fill={QUADRANT_COLORS[g.quadrant] ?? "#94a3b8"}
                fillOpacity={0.82}
                cursor="pointer"
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
      <span className="chart-caption">机会分 = 需求热度 ×（100 − 供给）× 口碑系数 · 点击条目看详情</span>
    </div>
  );
});

function GenreDetail({
  genre,
  onNavigate,
}: {
  genre: MarketGenre;
  onNavigate?: (t: ViewNavTarget) => void;
}) {
  const platEntries = Object.entries(genre.platforms).sort((a, b) => b[1] - a[1]);
  return (
    <div className="market-detail">
      <div className="market-detail-head">
        <div>
          <h3>
            {genre.plain}
            <span className="track-subtitle">{genre.subtitle}</span>
          </h3>
          <p className="track-meaning">
            <span
              className="quadrant-pill"
              style={{ borderColor: QUADRANT_COLORS[genre.quadrant] }}
            >
              {genre.quadrant_label}
            </span>{" "}
            {genre.verdict} — {genre.verdict_reason}
          </p>
        </div>
        <div className="market-detail-score">
          <strong>{genre.opportunity_score}</strong>
          <span className="muted small">机会分</span>
        </div>
      </div>

      <div className="market-detail-metrics">
        <span>在库 {genre.game_count} 款（占 {genre.share_pct}%）</span>
        <span>需求指数 {genre.demand_index}</span>
        <span>供给指数 {genre.supply_index}</span>
        {genre.avg_score != null ? <span>均分 {genre.avg_score}（{genre.rated_n} 款有评分）</span> : null}
        {genre.avg_price != null ? <span>付费均价 ¥{genre.avg_price}</span> : null}
        <span>免费占比 {genre.free_share_pct}%</span>
        {genre.new_30d > 0 ? <span>近 30 天 +{genre.new_30d} 款</span> : null}
        {genre.news_mentions > 0 ? <span>30 天资讯提及 {genre.news_mentions} 次</span> : null}
      </div>

      {genre.insufficient ? (
        <p className="insufficient-hint">⚠ 样本不足 5 款，此品类结论仅供参考，别据此决策。</p>
      ) : null}

      {platEntries.length ? (
        <p className="muted small">
          平台分布：
          {platEntries.map(([p, n]) => `${p} ${n} 款`).join(" · ")}
        </p>
      ) : null}

      {genre.top_games.length ? (
        <ul className="track-game-list">
          {genre.top_games.map((g) => (
            <li key={g.id}>
              <strong>{g.title}</strong>
              <PlatformBadge platform={g.platform} />
              {g.score != null ? <span className="score-num">★ {g.score}</span> : null}
              <span className="muted small">{formatPrice(g.price, g.is_free)}</span>
              {g.store_url ? (
                <a className="linkish" href={g.store_url} target="_blank" rel="noreferrer">
                  商店 ↗
                </a>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted small">暂无代表作数据 — 多爬几轮后这里会出现同品类高分作品。</p>
      )}

      {onNavigate ? (
        <div className="btn-row">
          <button
            type="button"
            className="btn ghost small"
            onClick={() => onNavigate({ view: "catalog", q: genre.tag })}
          >
            目录搜「{genre.tag}」
          </button>
          <button
            type="button"
            className="btn ghost small"
            onClick={() => onNavigate({ view: "combos", tags: [genre.tag] })}
          >
            类型实验室找组合
          </button>
          <button
            type="button"
            className="btn ghost small"
            onClick={() => onNavigate({ view: "ua", tags: [genre.tag] })}
          >
            买量渠道推荐
          </button>
        </div>
      ) : null}
    </div>
  );
}

type Props = {
  dataEpoch?: number;
  onNavigate?: (target: ViewNavTarget) => void;
  onTriggerCrawl?: () => void | Promise<void>;
  crawlBusy?: boolean;
};

export function MarketPanel({ dataEpoch = 0, onNavigate, onTriggerCrawl, crawlBusy = false }: Props) {
  const [data, setData] = useState<MarketMap | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [role, setRole] = useState<RoleId>(() => {
    const saved = window.localStorage.getItem("gi_market_role");
    return (ROLE_TABS.some((r) => r.id === saved) ? saved : "investor") as RoleId;
  });
  const [sort, setSort] = useState<SortId>("opportunity");
  const [selectedTag, setSelectedTag] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const m = await api.marketMap(24);
      setData(m);
      setSelectedTag((cur) => cur ?? m.genres[0]?.tag ?? null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load, dataEpoch]);

  const pickRole = (id: RoleId) => {
    setRole(id);
    window.localStorage.setItem("gi_market_role", id);
  };

  const sorted = useMemo(
    () => (data ? sortGenres(data.genres, sort) : []),
    [data, sort],
  );
  const selected = useMemo(
    () => sorted.find((g) => g.tag === selectedTag) ?? sorted[0] ?? null,
    [sorted, selectedTag],
  );

  if (loading && !data) {
    return (
      <div className="panel">
        <p className="muted small" style={{ marginBottom: 12 }}>
          正在聚合品类供需与机会象限…
        </p>
        <SkeletonBlock rows={12} tall />
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="panel">
        <EmptyState
          title="市场地图加载失败"
          hint={error}
          action={
            <button type="button" className="btn" onClick={() => void load()}>
              重试
            </button>
          }
        />
      </div>
    );
  }

  if (!data || data.empty) {
    return (
      <div className="panel">
        <EmptyState
          title="数据还不够画市场地图"
          hint={data?.message ?? "请先点「立即更新」爬取真实数据。不会用假数据凑图。"}
          action={
            onTriggerCrawl ? (
              <button
                type="button"
                className="btn"
                disabled={crawlBusy}
                onClick={() => void onTriggerCrawl()}
              >
                {crawlBusy ? "更新中…" : "立即更新"}
              </button>
            ) : undefined
          }
        />
      </div>
    );
  }

  const advice = data.roles[role];

  return (
    <div className="view-stack market-board">
      <section className="panel hero-panel">
        <div className="panel-head">
          <div>
            <h2>一句话看市场</h2>
            <p className="hint">{data.headline}</p>
          </div>
          <button type="button" className="btn ghost" onClick={() => void load()}>
            刷新
          </button>
        </div>
        <p className="chart-meta muted small">
          {data.source} · 样本 {data.sample.games} 款 · {data.sample.genres} 个品类 ·{" "}
          {shortDate(data.as_of)}
        </p>

        <div className="seg role-seg" role="group" aria-label="选择角色">
          {ROLE_TABS.map((r) => (
            <button
              key={r.id}
              type="button"
              className={`seg-btn${role === r.id ? " on" : ""}`}
              onClick={() => pickRole(r.id)}
            >
              {r.icon} {r.label}
            </button>
          ))}
        </div>
        {advice ? (
          <div className="role-advice">
            <h3>{advice.title}</h3>
            <ol className="role-actions">
              {advice.actions.map((a, i) => (
                <li key={i}>{a}</li>
              ))}
            </ol>
          </div>
        ) : null}
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>机会象限</h2>
            <p className="section-meaning">
              纵轴是需求热度（资讯/榜单/新品/在线人数合成），横轴是供给（竞品多少）。左上角 = 有人要、还没人做。
            </p>
          </div>
        </div>
        <div className="market-chart-grid">
          <QuadrantChart genres={sorted} selectedTag={selected?.tag ?? null} onPick={setSelectedTag} />
          <OpportunityBars genres={sorted} onPick={setSelectedTag} />
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>品类清单</h2>
            <p className="section-meaning">点击任意品类查看代表作与跳转入口</p>
          </div>
          <div className="seg" role="group" aria-label="排序">
            {SORTS.map((s) => (
              <button
                key={s.id}
                type="button"
                className={`seg-btn${sort === s.id ? " on" : ""}`}
                onClick={() => setSort(s.id)}
              >
                {s.label}
              </button>
            ))}
          </div>
        </div>

        <div className="market-list-grid">
          <ul className="market-genre-list scrollbar-dark">
            {sorted.map((g) => (
              <li key={g.tag}>
                <button
                  type="button"
                  className={`market-genre-row${selected?.tag === g.tag ? " on" : ""}`}
                  onClick={() => setSelectedTag(g.tag)}
                >
                  <span
                    className="quadrant-dot"
                    style={{ background: QUADRANT_COLORS[g.quadrant] ?? "#94a3b8" }}
                    title={g.quadrant_label}
                  />
                  <span className="market-genre-name">
                    <strong>{g.plain}</strong>
                    <span className="muted small">{g.subtitle}</span>
                  </span>
                  <span className="market-genre-nums muted small">
                    {g.game_count} 款
                    {g.avg_score != null ? ` · ★${g.avg_score}` : ""}
                  </span>
                  <span className="market-genre-opp">{g.opportunity_score}</span>
                </button>
              </li>
            ))}
          </ul>
          {selected ? <GenreDetail genre={selected} onNavigate={onNavigate} /> : null}
        </div>
      </section>

      <footer className="panel risk-panel footer-small">
        <p className="muted small">{data.risk_notes.join(" ")}</p>
      </footer>
    </div>
  );
}
