import { useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  formatPrice,
  PLATFORM_COLORS,
  PLATFORM_IDS,
  PLATFORM_NAMES,
  RANKING_CATEGORIES,
  shortDate,
  type CompareResult,
  type GameRow,
  type HistoryPayload,
  type Mover,
  type NewsItem,
  type Overview,
  type PlatformStat,
  type Prediction,
  type RankingRow,
  type TagItem,
} from "./api";
import { AnimatedNumber, EmptyState, PlatformBadge, SkeletonBlock } from "./feedback";

const TOOLTIP_STYLE = {
  background: "#0f172a",
  border: "1px solid rgba(148,163,184,0.2)",
  borderRadius: 8,
  fontSize: 12,
};

const CHART_GRID = "rgba(148,163,184,0.14)";
const CHART_AXIS = "#94a3b8";

type SeriesKey = "price" | "score" | "players";

export function OverviewPanel({
  overview,
  platforms,
  movers,
  news,
  onOpenNews,
  onOpenMovers,
  onSelectGame,
  onOpenInvest,
}: {
  overview: Overview;
  platforms: PlatformStat[];
  movers: Mover[];
  news: NewsItem[];
  onOpenNews: () => void;
  onOpenMovers: () => void;
  onSelectGame: (id: number) => void;
  onOpenInvest?: () => void;
}) {
  const platformCount = Object.fromEntries(
    overview.platforms.map((p) => [p.platform, p.count]),
  );

  if (overview.empty || overview.game_count === 0) {
    return (
      <div className="view-stack">
        <section className="panel">
          <EmptyState
            title="暂无真实数据，请先爬取"
            hint={
              overview.message ||
              "侧栏点击「立即更新」拉取 Steam / Epic / TapTap / GOG / Xbox / PSN / itch。默认不注入演示假游戏。"
            }
          />
        </section>
      </div>
    );
  }

  const pieData = platforms
    .filter((p) => p.game_count > 0)
    .map((p) => ({
      name: p.label,
      value: p.game_count,
      platform: p.platform,
    }));

  return (
    <div className="view-stack">
      <section className="stats">
        <div className="stat">
          <div className="label">收录游戏</div>
          <div className="value">
            <AnimatedNumber value={overview.game_count} />
          </div>
        </div>
        <div className="stat">
          <div className="label">资讯条目</div>
          <div className="value">
            <AnimatedNumber value={overview.news_count} />
          </div>
        </div>
        <div className="stat">
          <div className="label">免费 / 限免</div>
          <div className="value">
            <AnimatedNumber value={overview.free_count} />
          </div>
        </div>
        <div className="stat">
          <div className="label">平均折扣</div>
          <div className="value">
            <AnimatedNumber value={overview.avg_discount || 0} suffix="%" />
          </div>
        </div>
      </section>
      <p className="hint meta-line" style={{ marginTop: -8 }}>
        来源：{overview.source ?? "SQLite crawl"}
        {overview.tag_count != null ? ` · 标签 ${overview.tag_count}` : ""}
        {overview.as_of ? ` · ${shortDate(overview.as_of)}` : ""}
        {onOpenInvest ? (
          <>
            {" · "}
            <button type="button" className="linkish" onClick={onOpenInvest}>
              打开 YC 投资看板 →
            </button>
          </>
        ) : null}
      </p>

      <section className="grid">
        <article className="panel">
          <div className="panel-head">
            <div>
              <h2>平台快览</h2>
              <p className="hint">
                {PLATFORM_IDS.map((p) => `${PLATFORM_NAMES[p]} ${platformCount[p] ?? 0}`).join(" · ")}
              </p>
            </div>
          </div>
          <div className="chart-box h-220">
            <ResponsiveContainer>
              <BarChart data={platforms}>
                <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
                <XAxis dataKey="label" stroke={CHART_AXIS} />
                <YAxis stroke={CHART_AXIS} allowDecimals={false} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Legend />
                <Bar dataKey="game_count" name="游戏数" fill="#2dd4bf" radius={[6, 6, 0, 0]} />
                <Bar dataKey="news_count" name="资讯" fill="#38bdf8" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </article>

        <article className="panel">
          <div className="panel-head">
            <div>
              <h2>平台份额</h2>
              <p className="hint">按收录游戏数 · n={overview.game_count}</p>
            </div>
          </div>
          {pieData.length === 0 ? (
            <EmptyState title="样本不足" />
          ) : (
            <div className="chart-box h-220">
              <ResponsiveContainer>
                <PieChart>
                  <Pie
                    data={pieData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={48}
                    outerRadius={78}
                    paddingAngle={2}
                  >
                    {pieData.map((d) => (
                      <Cell key={d.platform} fill={PLATFORM_COLORS[d.platform] ?? "#38bdf8"} />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </article>
      </section>

      <section className="grid">
        <article className="panel">
          <div className="panel-head">
            <div>
              <h2>最新资讯</h2>
              <p className="hint">筛选后同步 · 点击查看更多</p>
            </div>
            <button type="button" className="btn ghost" onClick={onOpenNews}>
              全部资讯
            </button>
          </div>
          {news.length === 0 ? (
            <EmptyState title="暂无资讯" hint="试试切换平台或清空关键词" />
          ) : (
            <ul className="news-list compact stagger">
              {news.slice(0, 5).map((n) => (
                <li key={n.id} className="news-item">
                  <div className="meta">
                    <PlatformBadge platform={n.platform} />
                    <span>{shortDate(n.published_at || n.captured_at)}</span>
                  </div>
                  <strong>{n.title}</strong>
                </li>
              ))}
            </ul>
          )}
        </article>

        <article className="panel">
          <div className="panel-head">
            <div>
              <h2>在线热度 Top</h2>
              <p className="hint">Steam 当前在线（有数据时）</p>
            </div>
          </div>
          {overview.top_players.length === 0 ? (
            <EmptyState title="暂无在线数据" hint="爬取 Steam 玩家数后出现" />
          ) : (
            <div className="chart-box h-220">
              <ResponsiveContainer>
                <BarChart
                  data={overview.top_players.map((p) => ({
                    ...p,
                    name: p.title.length > 10 ? `${p.title.slice(0, 10)}…` : p.title,
                  }))}
                  layout="vertical"
                  margin={{ left: 8, right: 12 }}
                >
                  <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
                  <XAxis type="number" stroke={CHART_AXIS} />
                  <YAxis type="category" dataKey="name" width={100} stroke={CHART_AXIS} tick={{ fontSize: 11 }} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Bar dataKey="player_count" name="在线" fill="#66c0f4" radius={[0, 6, 6, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </article>
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>价格波动 Top</h2>
            <p className="hint">点击条目可跳转历史曲线</p>
          </div>
          <button type="button" className="btn ghost" onClick={onOpenMovers}>
            查看曲线
          </button>
        </div>
        {movers.length === 0 ? (
          <EmptyState title="暂无波动数据" hint="多次爬取价格后可对比价差" />
        ) : (
          <div className="chart-box h-260">
            <ResponsiveContainer>
              <BarChart
                data={movers.map((m) => ({
                  ...m,
                  name: m.title.length > 8 ? `${m.title.slice(0, 8)}…` : m.title,
                }))}
                layout="vertical"
                margin={{ left: 8, right: 12 }}
              >
                <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
                <XAxis type="number" stroke={CHART_AXIS} tick={{ fontSize: 12 }} />
                <YAxis
                  type="category"
                  dataKey="name"
                  width={96}
                  stroke={CHART_AXIS}
                  tick={{ fontSize: 12 }}
                />
                <Tooltip
                  contentStyle={TOOLTIP_STYLE}
                  formatter={(v: number) => [`¥${v}`, "价差"]}
                  labelFormatter={(_, payload) => payload?.[0]?.payload?.title ?? ""}
                />
                <Bar
                  dataKey="delta"
                  name="价差 ¥"
                  radius={[0, 6, 6, 0]}
                  cursor="pointer"
                  onClick={(d) => {
                    const id = (d as { id?: number }).id;
                    if (id) onSelectGame(id);
                  }}
                >
                  {movers.map((m) => (
                    <Cell key={m.id} fill={PLATFORM_COLORS[m.platform] ?? "#38bdf8"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </section>
    </div>
  );
}

export function NewsPanel({
  news,
  loading,
}: {
  news: NewsItem[];
  loading?: boolean;
}) {
  const [expanded, setExpanded] = useState<number | null>(null);

  if (loading) {
    return (
      <article className="panel">
        <h2>资讯流</h2>
        <SkeletonBlock rows={8} tall />
      </article>
    );
  }

  return (
    <article className="panel">
      <div className="panel-head">
        <div>
          <h2>多平台资讯流</h2>
          <p className="hint">可展开摘要 · 外链新窗口打开 · 受顶部筛选影响</p>
        </div>
        <span className="chip soft">{news.length} 条</span>
      </div>
      {news.length === 0 ? (
        <EmptyState title="没有匹配的资讯" hint="调整平台或关键词后再试" />
      ) : (
        <ul className="news-list stagger">
          {news.map((n) => {
            const open = expanded === n.id;
            return (
              <li key={n.id} className={`news-item interactive${open ? " open" : ""}`}>
                <button
                  type="button"
                  className="news-toggle"
                  onClick={() => setExpanded(open ? null : n.id)}
                  aria-expanded={open}
                >
                  <div className="meta">
                    <PlatformBadge platform={n.platform} />
                    <span>{shortDate(n.published_at || n.captured_at)}</span>
                    {n.game_title ? <span>{n.game_title}</span> : null}
                  </div>
                  <strong>{n.title}</strong>
                  {open && n.summary ? <p className="news-summary">{n.summary}</p> : null}
                  {!open && n.summary ? (
                    <span className="muted clamp-1">{n.summary}</span>
                  ) : null}
                </button>
                <div className="news-actions">
                  <span className="muted">{open ? "收起" : "展开"}</span>
                  {n.url ? (
                    <a href={n.url} target="_blank" rel="noreferrer" className="link-btn">
                      打开原文 ↗
                    </a>
                  ) : (
                    <span className="muted">无外链</span>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </article>
  );
}

export function HistoryPanel({
  games,
  selectedId,
  compareId,
  onSelect,
  onCompare,
  history,
  compareHistory,
  historyLoading,
}: {
  games: GameRow[];
  selectedId: number | null;
  compareId: number | null;
  onSelect: (id: number) => void;
  onCompare: (id: number | null) => void;
  history: HistoryPayload | null;
  compareHistory: HistoryPayload | null;
  historyLoading?: boolean;
}) {
  const [visible, setVisible] = useState<Record<SeriesKey, boolean>>({
    price: true,
    score: true,
    players: true,
  });

  const chart = useMemo(() => {
    if (!history?.found) return [];
    const map = new Map<string, Record<string, number | string>>();
    for (const p of history.prices) {
      const day = shortDate(p.captured_at);
      map.set(day, { ...(map.get(day) ?? { day }), price: p.price });
    }
    for (const r of history.ratings) {
      const day = shortDate(r.captured_at);
      map.set(day, { ...(map.get(day) ?? { day }), score: r.score });
    }
    for (const p of history.players) {
      const day = shortDate(p.captured_at);
      map.set(day, { ...(map.get(day) ?? { day }), players: p.player_count });
    }
    if (compareHistory?.found) {
      for (const p of compareHistory.prices) {
        const day = shortDate(p.captured_at);
        map.set(day, { ...(map.get(day) ?? { day }), priceB: p.price });
      }
      for (const r of compareHistory.ratings) {
        const day = shortDate(r.captured_at);
        map.set(day, { ...(map.get(day) ?? { day }), scoreB: r.score });
      }
    }
    return [...map.values()].sort((a, b) => String(a.day).localeCompare(String(b.day)));
  }, [history, compareHistory]);

  const primary = history?.game;
  const secondary = compareHistory?.game;

  return (
    <div className="view-stack">
      <article className="panel">
        <div className="panel-head">
          <div>
            <h2>历史曲线 · 价格 / 评分 / 在线</h2>
            <p className="hint">图例可点击显隐 · 可选择第二款游戏对比价格与评分</p>
          </div>
        </div>
        <div className="toolbar">
          <label className="field">
            <span>主游戏</span>
            <select
              value={selectedId ?? ""}
              onChange={(e) => onSelect(Number(e.target.value))}
            >
              {games.map((g) => (
                <option key={g.id} value={g.id}>
                  [{PLATFORM_NAMES[g.platform]}] {g.title}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>对比游戏</span>
            <select
              value={compareId ?? ""}
              onChange={(e) => {
                const v = e.target.value;
                onCompare(v ? Number(v) : null);
              }}
            >
              <option value="">不对比</option>
              {games
                .filter((g) => g.id !== selectedId)
                .map((g) => (
                  <option key={g.id} value={g.id}>
                    [{PLATFORM_NAMES[g.platform]}] {g.title}
                  </option>
                ))}
            </select>
          </label>
          <div className="series-toggles">
            {(
              [
                ["price", "价格"],
                ["score", "评分"],
                ["players", "在线"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={`chip toggle${visible[key] ? " on" : ""}`}
                onClick={() => setVisible((s) => ({ ...s, [key]: !s[key] }))}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {historyLoading ? (
          <SkeletonBlock rows={6} tall />
        ) : chart.length === 0 ? (
          <EmptyState title="暂无历史快照" hint="换一款游戏或放宽时间范围" />
        ) : (
          <div className="chart-box h-320">
            <ResponsiveContainer>
              <LineChart data={chart}>
                <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
                <XAxis dataKey="day" stroke={CHART_AXIS} tick={{ fontSize: 12 }} />
                <YAxis yAxisId="left" stroke={CHART_AXIS} tick={{ fontSize: 12 }} />
                <YAxis
                  yAxisId="right"
                  orientation="right"
                  stroke={CHART_AXIS}
                  tick={{ fontSize: 12 }}
                />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Legend
                  onClick={(e) => {
                    const key = String(e.dataKey) as SeriesKey | "priceB" | "scoreB";
                    if (key === "price" || key === "score" || key === "players") {
                      setVisible((s) => ({ ...s, [key]: !s[key] }));
                    }
                  }}
                />
                {visible.price ? (
                  <Line
                    yAxisId="left"
                    type="monotone"
                    dataKey="price"
                    name={primary ? `价格 · ${primary.title}` : "价格 ¥"}
                    stroke="#2dd4bf"
                    strokeWidth={2}
                    dot={false}
                    activeDot={{ r: 4 }}
                  />
                ) : null}
                {visible.score ? (
                  <Line
                    yAxisId="left"
                    type="monotone"
                    dataKey="score"
                    name={primary ? `评分 · ${primary.title}` : "评分"}
                    stroke="#fbbf24"
                    strokeWidth={2}
                    dot={false}
                    activeDot={{ r: 4 }}
                  />
                ) : null}
                {visible.players ? (
                  <Line
                    yAxisId="right"
                    type="monotone"
                    dataKey="players"
                    name="在线人数"
                    stroke="#38bdf8"
                    strokeWidth={2}
                    dot={false}
                    activeDot={{ r: 4 }}
                  />
                ) : null}
                {compareId && visible.price ? (
                  <Line
                    yAxisId="left"
                    type="monotone"
                    dataKey="priceB"
                    name={secondary ? `价格 · ${secondary.title}` : "对比价格"}
                    stroke="#a78bfa"
                    strokeWidth={2}
                    strokeDasharray="5 4"
                    dot={false}
                  />
                ) : null}
                {compareId && visible.score ? (
                  <Line
                    yAxisId="left"
                    type="monotone"
                    dataKey="scoreB"
                    name={secondary ? `评分 · ${secondary.title}` : "对比评分"}
                    stroke="#fb7185"
                    strokeWidth={2}
                    strokeDasharray="5 4"
                    dot={false}
                  />
                ) : null}
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
        {primary?.description ? <p className="muted block-note">{primary.description}</p> : null}
      </article>
    </div>
  );
}

export function TagsPanel({
  tags,
  predictions,
  predictNote,
  platforms,
}: {
  tags: TagItem[];
  predictions: Prediction[];
  predictNote: string;
  platforms: PlatformStat[];
}) {
  const [hiddenBars, setHiddenBars] = useState<Record<string, boolean>>({});
  const genreBars = tags
    .filter((t) => t.tag_type === "genre")
    .slice(0, 8)
    .map((t) => ({ name: t.tag, count: t.count }));
  const maxPredict = predictions[0]?.score ?? 1;

  return (
    <div className="grid-3">
      <article className="panel">
        <h2>玩法 / 标签汇总</h2>
        <p className="hint">点击图例可隐藏系列 · 标签可点选高亮</p>
        <div className="chart-box h-240">
          <ResponsiveContainer>
            <BarChart data={genreBars}>
              <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
              <XAxis
                dataKey="name"
                stroke={CHART_AXIS}
                tick={{ fontSize: 11 }}
                interval={0}
                angle={-20}
                textAnchor="end"
                height={60}
              />
              <YAxis stroke={CHART_AXIS} allowDecimals={false} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Bar dataKey="count" name="游戏数" fill="#2dd4bf" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="tag-cloud">
          {tags
            .filter((t) => t.tag_type === "tag")
            .slice(0, 14)
            .map((t) => (
              <button
                key={t.tag}
                type="button"
                className={`tag-pill${hiddenBars[t.tag] ? " dim" : ""}`}
                onClick={() =>
                  setHiddenBars((s) => ({ ...s, [t.tag]: !s[t.tag] }))
                }
              >
                {t.tag}
                <strong>{t.count}</strong>
              </button>
            ))}
        </div>
      </article>

      <article className="panel">
        <h2>趋势预测</h2>
        <p className="hint">{predictNote}</p>
        {predictions.length === 0 ? (
          <EmptyState title="暂无预测" />
        ) : (
          <div className="stagger">
            {predictions.map((p, i) => (
              <div key={p.genre} className="predict-item">
                <div className="predict-rank">{i + 1}</div>
                <div>
                  <strong>{p.genre}</strong>
                  <div className="muted small">{p.reason}</div>
                  <div className="bar">
                    <span style={{ width: `${Math.round((p.score / maxPredict) * 100)}%` }} />
                  </div>
                </div>
                <div className="predict-score">{p.score}</div>
              </div>
            ))}
          </div>
        )}
      </article>

      <article className="panel">
        <h2>平台概览</h2>
        <p className="hint">游戏数 · 均分 · 资讯 · 付费均价</p>
        <div className="chart-box h-220">
          <ResponsiveContainer>
            <BarChart data={platforms}>
              <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
              <XAxis dataKey="label" stroke={CHART_AXIS} />
              <YAxis stroke={CHART_AXIS} allowDecimals={false} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Legend />
              <Bar dataKey="game_count" name="游戏数" fill="#2dd4bf" radius={[6, 6, 0, 0]} />
              <Bar dataKey="news_count" name="资讯" fill="#38bdf8" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <ul className="game-list">
          {platforms.map((p) => (
            <li key={p.platform} className="game-item">
              <div className="meta">
                <PlatformBadge platform={p.platform} />
                <span>均分 {p.avg_score ?? "—"}</span>
                <span>免费 {p.free_count}</span>
                <span>付费均价 {p.avg_price != null ? `¥${p.avg_price}` : "—"}</span>
              </div>
            </li>
          ))}
        </ul>
      </article>
    </div>
  );
}

export function ComparePanel({
  compareQ,
  setCompareQ,
  compare,
  compareLoading,
  onSearch,
  crossPrice,
  onPickGame,
}: {
  compareQ: string;
  setCompareQ: (v: string) => void;
  compare: CompareResult | null;
  compareLoading?: boolean;
  onSearch: () => void;
  crossPrice: { title: string; platform: string; day: string; price: number }[];
  onPickGame: (game: GameRow) => void;
}) {
  const titles = useMemo(() => {
    const set = new Set(crossPrice.map((r) => r.title));
    return [...set];
  }, [crossPrice]);
  const [crossTitle, setCrossTitle] = useState(titles[0] ?? "艾尔登法环");
  const [hiddenPlatforms, setHiddenPlatforms] = useState<Record<string, boolean>>({});

  const crossChart = useMemo(() => {
    const byDay = new Map<string, Record<string, string | number>>();
    for (const row of crossPrice) {
      if (row.title !== crossTitle) continue;
      const cur = byDay.get(row.day) ?? { day: row.day };
      cur[row.platform] = row.price;
      byDay.set(row.day, cur);
    }
    return [...byDay.values()].sort((a, b) => String(a.day).localeCompare(String(b.day)));
  }, [crossPrice, crossTitle]);

  return (
    <div className="grid">
      <article className="panel">
        <h2>跨平台价格对比</h2>
        <p className="hint">模糊匹配 · 点击行查看详情 / 跳转曲线</p>
        <div className="toolbar">
          <input
            value={compareQ}
            onChange={(e) => setCompareQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") onSearch();
            }}
            placeholder="输入游戏名，如 悟空 / 法环 / 原神"
            style={{ minWidth: 200, flex: 1 }}
          />
          <button type="button" className="btn" onClick={onSearch} disabled={compareLoading}>
            {compareLoading ? "查询中…" : "比价"}
          </button>
        </div>
        {compareLoading ? (
          <SkeletonBlock rows={5} />
        ) : !compare ? (
          <EmptyState title="输入关键词后比价" hint="支持回车提交" />
        ) : compare.results.length === 0 ? (
          <EmptyState title={`「${compare.query}」无匹配结果`} hint="换个关键词试试" />
        ) : (
          <>
            <p className="muted">
              「{compare.query}」匹配 {compare.match_count} 条
              {compare.cheapest
                ? ` · 当前最便宜：${PLATFORM_NAMES[compare.cheapest.platform]} ${formatPrice(compare.cheapest.price, compare.cheapest.is_free)}`
                : ""}
            </p>
            <table className="compare-table">
              <thead>
                <tr>
                  <th>平台</th>
                  <th>标题</th>
                  <th>价格</th>
                  <th>折扣</th>
                  <th>评分</th>
                </tr>
              </thead>
              <tbody>
                {compare.results.map((r) => (
                  <tr
                    key={`${r.platform}-${r.id}`}
                    className="clickable"
                    onClick={() => onPickGame(r)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") onPickGame(r);
                    }}
                    tabIndex={0}
                  >
                    <td>
                      <PlatformBadge platform={r.platform} />
                    </td>
                    <td>{r.title}</td>
                    <td>{formatPrice(r.price, r.is_free)}</td>
                    <td>{r.discount_pct ? `${r.discount_pct}%` : "—"}</td>
                    <td>{r.score ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </article>

      <article className="panel">
        <div className="panel-head">
          <div>
            <h2>同作跨平台价格走势</h2>
            <p className="hint">切换游戏 · 图例点击隐藏平台</p>
          </div>
        </div>
        <div className="toolbar">
          <select value={crossTitle} onChange={(e) => setCrossTitle(e.target.value)}>
            {(titles.length ? titles : ["艾尔登法环", "黑神话：悟空"]).map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </div>
        {crossChart.length === 0 ? (
          <EmptyState title="暂无跨平台价格序列" />
        ) : (
          <div className="chart-box h-300">
            <ResponsiveContainer>
              <AreaChart data={crossChart}>
                <defs>
                  <linearGradient id="steamFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={PLATFORM_COLORS.steam} stopOpacity={0.35} />
                    <stop offset="100%" stopColor={PLATFORM_COLORS.steam} stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="epicFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#94a3b8" stopOpacity={0.3} />
                    <stop offset="100%" stopColor="#94a3b8" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
                <XAxis dataKey="day" stroke={CHART_AXIS} tick={{ fontSize: 12 }} />
                <YAxis stroke={CHART_AXIS} tick={{ fontSize: 12 }} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Legend
                  onClick={(e) => {
                    const key = String(e.dataKey);
                    setHiddenPlatforms((s) => ({ ...s, [key]: !s[key] }));
                  }}
                />
                {!hiddenPlatforms.steam ? (
                  <Area
                    type="monotone"
                    dataKey="steam"
                    name="Steam"
                    stroke={PLATFORM_COLORS.steam}
                    fill="url(#steamFill)"
                    strokeWidth={2}
                  />
                ) : null}
                {!hiddenPlatforms.epic ? (
                  <Area
                    type="monotone"
                    dataKey="epic"
                    name="Epic"
                    stroke="#94a3b8"
                    fill="url(#epicFill)"
                    strokeWidth={2}
                  />
                ) : null}
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </article>
    </div>
  );
}

export function RankingsPanel({
  rankings,
  rankingAt,
  rankPlatform,
  setRankPlatform,
  rankCat,
  setRankCat,
  loading,
  onSelectRanking,
  onRefresh,
  crawlBusy,
}: {
  rankings: RankingRow[];
  rankingAt: string | null;
  rankPlatform: string;
  setRankPlatform: (v: string) => void;
  rankCat: string;
  setRankCat: (v: string) => void;
  loading?: boolean;
  onSelectRanking: (row: RankingRow) => void;
  onRefresh?: () => void;
  crawlBusy?: boolean;
}) {
  const platformLabel = PLATFORM_NAMES[rankPlatform] ?? rankPlatform;
  const categories = RANKING_CATEGORIES[rankPlatform] ?? [{ id: rankCat, label: rankCat }];

  return (
    <article className="panel">
      <div className="panel-head">
        <div>
          <h2>多平台排行榜</h2>
          <p className="hint">
            {platformLabel} · {categories.find((c) => c.id === rankCat)?.label ?? rankCat} · 快照{" "}
            {shortDate(rankingAt) || "—"} · 点击条目查看详情
          </p>
        </div>
      </div>
      <div className="seg" style={{ marginBottom: "0.75rem" }}>
        {PLATFORM_IDS.map((id) => (
          <button
            key={id}
            type="button"
            className={`seg-btn chip-${id}${rankPlatform === id ? " on" : ""}`}
            onClick={() => setRankPlatform(id)}
          >
            {PLATFORM_NAMES[id] ?? id}
          </button>
        ))}
      </div>
      <div className="seg" style={{ marginBottom: "0.75rem" }}>
        {categories.map(({ id, label }) => (
          <button
            key={id}
            type="button"
            className={`seg-btn${rankCat === id ? " on" : ""}`}
            onClick={() => setRankCat(id)}
          >
            {label}
          </button>
        ))}
      </div>
      {loading ? (
        <SkeletonBlock rows={10} />
      ) : rankings.length === 0 ? (
        <EmptyState
          title="暂无数据，请先更新"
          hint={`${platformLabel} 的「${categories.find((c) => c.id === rankCat)?.label ?? rankCat}」榜单尚未抓取。侧栏点击「立即更新」或下方按钮触发全平台爬取。`}
          action={
            onRefresh ? (
              <button type="button" className="btn" onClick={onRefresh} disabled={crawlBusy}>
                {crawlBusy ? "更新中…" : "立即更新榜单"}
              </button>
            ) : null
          }
        />
      ) : (
        <ul className="rank-list stagger">
          {rankings.map((r) => {
            const label = r.title || r.platform_id || `#${r.rank}`;
            const priceLabel =
              r.is_free || r.price === 0
                ? "免费"
                : r.price != null
                  ? `¥${r.price.toFixed(r.price >= 100 ? 0 : 2)}`
                  : null;
            return (
              <li key={`${r.rank}-${r.platform_id}`}>
                <button
                  type="button"
                  className="rank-item interactive"
                  onClick={() => onSelectRanking(r)}
                >
                  <span className="rank-num">#{r.rank}</span>
                  {r.cover_url ? (
                    <img className="rank-cover" src={r.cover_url} alt="" loading="lazy" />
                  ) : null}
                  <div className="rank-body">
                    <div className="rank-title-row">
                      <strong>{label}</strong>
                      <PlatformBadge platform={r.platform || rankPlatform} />
                    </div>
                    <div className="meta">
                      <span>评分 {r.score ?? "—"}</span>
                      {priceLabel ? <span>{priceLabel}</span> : null}
                      {r.pending ? (
                        <span className="muted">待更新 · {r.platform_id}</span>
                      ) : (
                        <span className="muted">查看详情 →</span>
                      )}
                    </div>
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </article>
  );
}

export function CatalogPanel({
  games,
  selectedId,
  onSelect,
  loading,
}: {
  games: GameRow[];
  selectedId: number | null;
  onSelect: (g: GameRow) => void;
  loading?: boolean;
}) {
  if (loading) {
    return (
      <article className="panel">
        <h2>游戏目录</h2>
        <SkeletonBlock rows={8} tall />
      </article>
    );
  }

  return (
    <article className="panel">
      <div className="panel-head">
        <div>
          <h2>游戏目录</h2>
          <p className="hint">点击查看详情并跳转历史曲线 · 跟随顶部筛选</p>
        </div>
        <span className="chip soft">{games.length} 款</span>
      </div>
      {games.length === 0 ? (
        <EmptyState title="没有匹配的游戏" hint="清空关键词或切换「全部平台」" />
      ) : (
        <ul className="catalog-grid stagger">
          {games.map((g) => (
            <li key={g.id}>
              <button
                type="button"
                className={`game-item interactive${selectedId === g.id ? " selected" : ""}`}
                onClick={() => onSelect(g)}
              >
                <div className="meta">
                  <PlatformBadge platform={g.platform} />
                  <span>{formatPrice(g.price, g.is_free)}</span>
                  {g.score != null ? <span>★ {g.score}</span> : null}
                </div>
                <strong>{g.title}</strong>
                {g.player_count != null ? (
                  <span className="muted">在线 {g.player_count.toLocaleString()}</span>
                ) : null}
              </button>
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}
