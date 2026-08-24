import { useCallback, useEffect, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  api,
  formatPrice,
  shortDate,
  shortDateTime,
  type CrawlStatus,
  type InvestPick,
  type InvestSummary,
  type InvestThesis,
  type InvestTrack,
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

const CONF_LABEL: Record<string, string> = {
  high: "数据较足",
  medium: "数据一般",
  low: "样本偏少",
};

const VERDICT_CLASS: Record<string, string> = {
  "值得小团队试": "verdict-good",
  "已拥挤，谨慎": "verdict-bad",
  "样本偏少，谨慎参考": "verdict-warn",
  "数据还太少，先点更新": "verdict-warn",
  "先观察，别急着投": "verdict-neutral",
};

const COMP_COLOR: Record<string, string> = {
  green: "#2dd4bf",
  yellow: "#fbbf24",
  red: "#f87171",
};

function Stars({ score }: { score: number | null | undefined }) {
  if (score == null) return <span className="muted">暂无评分</span>;
  const full = Math.round(score / 2);
  return (
    <span className="star-row" title={`${score} / 10`}>
      {"★".repeat(Math.min(5, full))}
      {"☆".repeat(Math.max(0, 5 - full))}
      <span className="score-num">{score}</span>
    </span>
  );
}

function ConfidenceBadge({ level }: { level: string }) {
  return (
    <span className={`conf-badge conf-${level}`}>{CONF_LABEL[level] ?? level}</span>
  );
}

function HeatBar({ pct }: { pct: number }) {
  return (
    <div className="heat-bar" title={`热度 ${pct}%`}>
      <div className="heat-bar-fill" style={{ width: `${Math.min(100, pct)}%` }} />
    </div>
  );
}

function MiniPriceHist({ bands }: { bands: { bin: string; count: number }[] }) {
  if (!bands?.some((b) => b.count > 0)) {
    return <span className="muted small">暂无价格数据</span>;
  }
  return (
    <div className="mini-chart">
      <ResponsiveContainer width="100%" height={56}>
        <BarChart data={bands} margin={{ top: 4, right: 4, bottom: 0, left: 4 }}>
          <XAxis dataKey="bin" hide />
          <Tooltip contentStyle={TOOLTIP_STYLE} />
          <Bar dataKey="count" radius={[3, 3, 0, 0]}>
            {bands.map((_, i) => (
              <Cell
                key={i}
                fill="#38bdf8"
                fillOpacity={0.5 + (bands[i].count > 0 ? 0.5 : 0.1)}
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
      <span className="chart-caption">价格带分布</span>
    </div>
  );
}

function freshnessLabel(crawlStatus: CrawlStatus | null): string {
  const at = crawlStatus?.last_success_at ?? crawlStatus?.last_job?.finished_at ?? null;
  if (!at) return "尚未成功爬取过 — 点「立即更新」拉真实数据";
  return `上次成功爬取：${shortDateTime(at)}`;
}

type TrackNav = {
  onOpenCatalog?: (q: string) => void;
  onOpenRankings?: () => void;
  onOpenUa?: (tags: string[]) => void;
  onOpenCombos?: (tags: string[]) => void;
};

function TrackRow({
  track,
  expanded,
  onToggle,
  nav,
}: {
  track: InvestTrack;
  expanded: boolean;
  onToggle: () => void;
  nav: TrackNav;
}) {
  const compColor = COMP_COLOR[track.competition.color] ?? "#94a3b8";
  const games = track.games ?? [];
  const catalogQ = track.tags[0] || track.subtitle || "";

  return (
    <article
      className={`track-row${track.insufficient ? " insufficient-row" : ""}${expanded ? " track-open" : ""}`}
    >
      <button type="button" className="track-row-toggle" onClick={onToggle} aria-expanded={expanded}>
        <div className="track-row-main">
          <div className="track-row-title">
            <h3>
              <span className="track-chevron" aria-hidden>
                {expanded ? "▾" : "▸"}
              </span>
              {track.plain_name}
            </h3>
            <span className="track-subtitle">{track.subtitle}</span>
          </div>
          <p className="track-meaning">{track.meaning}</p>
          <div className="track-metrics">
            <div className="metric">
              <span className="metric-label">热度</span>
              <HeatBar pct={track.heat.bar_pct} />
              <span className="metric-val">
                {track.heat.game_count} 款
                {track.heat.new_30d > 0 ? ` · 近30天+${track.heat.new_30d}` : ""}
                {track.heat.news_mentions > 0
                  ? ` · 资讯${track.heat.news_mentions}`
                  : ""}
              </span>
            </div>
            <div className="metric">
              <span className="metric-label">竞争</span>
              <span className="comp-dot" style={{ background: compColor }} />
              <span className="metric-val" style={{ color: compColor }}>
                {track.competition.level}（{track.competition.game_count} 款）
              </span>
            </div>
            <div className="metric">
              <span className="metric-label">口碑</span>
              <Stars score={track.avg_score} />
            </div>
            <div className="metric metric-price">
              <MiniPriceHist bands={track.price_bands} />
            </div>
          </div>
        </div>
        <div className="track-row-verdict">
          <span className={`verdict-pill ${VERDICT_CLASS[track.verdict] ?? "verdict-neutral"}`}>
            {track.verdict}
          </span>
          <p className="verdict-reason">{track.verdict_reason}</p>
          {track.insufficient ? (
            <p className="insufficient-hint">⚠ 样本 &lt;5，别过度解读</p>
          ) : (
            <ConfidenceBadge level={track.confidence} />
          )}
          <span className="track-expand-hint muted small">
            {expanded ? "收起代表作" : "点开看代表作"}
          </span>
        </div>
      </button>

      {expanded ? (
        <div className="track-expand">
          {games.length === 0 ? (
            <p className="muted small">
              库里还没有该组合的代表作列表。请先「立即更新」多爬几次，或去目录用标签关键词搜索。
            </p>
          ) : (
            <ul className="track-game-list">
              {games.map((g, i) => (
                <li key={`${g.id ?? g.title}-${i}`}>
                  <strong>{g.title ?? "未命名"}</strong>
                  {g.platform ? <PlatformBadge platform={g.platform} /> : null}
                  {g.score != null ? <Stars score={g.score} /> : null}
                  {g.price != null || g.is_free ? (
                    <span className="muted small">{formatPrice(g.price, g.is_free)}</span>
                  ) : null}
                  {g.store_url ? (
                    <a className="linkish" href={g.store_url} target="_blank" rel="noreferrer">
                      商店 ↗
                    </a>
                  ) : null}
                </li>
              ))}
            </ul>
          )}

          {track.insufficient ? (
            <p className="insufficient-guide">
              样本不足时建议：① 侧栏「立即更新」拉 Steam/Epic/TapTap；② 到「类型实验室」看单标签洞察；③
              不要用这一行做投决。
            </p>
          ) : null}

          <div className="track-cross-links btn-row">
            {nav.onOpenCatalog && catalogQ ? (
              <button
                type="button"
                className="btn ghost small"
                onClick={() => nav.onOpenCatalog?.(catalogQ)}
              >
                目录搜「{catalogQ}」
              </button>
            ) : null}
            {nav.onOpenRankings ? (
              <button type="button" className="btn ghost small" onClick={() => nav.onOpenRankings?.()}>
                看排行榜
              </button>
            ) : null}
            {nav.onOpenUa && track.tags.length ? (
              <button
                type="button"
                className="btn ghost small"
                onClick={() => nav.onOpenUa?.(track.tags)}
              >
                买量推荐
              </button>
            ) : null}
            {nav.onOpenCombos && track.tags.length >= 2 ? (
              <button
                type="button"
                className="btn ghost small"
                onClick={() => nav.onOpenCombos?.(track.tags)}
              >
                类型实验室
              </button>
            ) : null}
          </div>
        </div>
      ) : null}
    </article>
  );
}

function PickCard({ pick }: { pick: InvestPick }) {
  return (
    <li className="pick-card">
      <div className="pick-head">
        <strong>{pick.title}</strong>
        <PlatformBadge platform={pick.platform} />
      </div>
      <div className="pick-meta">
        {pick.score != null ? <Stars score={pick.score} /> : null}
        <span>{formatPrice(pick.price, pick.is_free)}</span>
        {pick.discount_pct ? (
          <span className="discount-tag">-{pick.discount_pct}%</span>
        ) : null}
      </div>
      {pick.tags.length > 0 ? (
        <div className="tag-chips">
          {pick.tags.slice(0, 5).map((t) => (
            <span key={t} className="tag-chip">
              {t}
            </span>
          ))}
        </div>
      ) : null}
      <p className="why-here">👉 {pick.why_here}</p>
      {pick.store_url ? (
        <a className="linkish" href={pick.store_url} target="_blank" rel="noreferrer">
          看商店页 ↗
        </a>
      ) : null}
    </li>
  );
}

type Props = {
  onTriggerCrawl?: () => void | Promise<void>;
  crawlBusy?: boolean;
  crawlMsg?: string | null;
  crawlStatus?: CrawlStatus | null;
  /** Bumps when App finishes a crawl — triggers invest data reload */
  dataEpoch?: number;
  onNavigate?: (target: ViewNavTarget) => void;
};

export function InvestPanel({
  onTriggerCrawl,
  crawlBusy = false,
  crawlMsg = null,
  crawlStatus = null,
  dataEpoch = 0,
  onNavigate,
}: Props) {
  const [summary, setSummary] = useState<InvestSummary | null>(null);
  const [picks, setPicks] = useState<InvestPick[]>([]);
  const [pickSort, setPickSort] = useState("opportunity");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [thesis, setThesis] = useState<InvestThesis | null>(null);
  const [thesisLoading, setThesisLoading] = useState(false);
  const [showThesis, setShowThesis] = useState(false);
  const [localCrawlMsg, setLocalCrawlMsg] = useState<string | null>(null);
  const [openTrack, setOpenTrack] = useState<string | null>(null);
  const wasBusy = useRef(false);

  const nav: TrackNav = {
    onOpenCatalog: onNavigate
      ? (q) => onNavigate({ view: "catalog", q })
      : undefined,
    onOpenRankings: onNavigate ? () => onNavigate({ view: "rankings" }) : undefined,
    onOpenUa: onNavigate
      ? (tags) => onNavigate({ view: "ua", tags })
      : undefined,
    onOpenCombos: onNavigate
      ? (tags) => onNavigate({ view: "combos", tags })
      : undefined,
  };

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [s, p] = await Promise.all([
        api.investSummary(),
        api.investPicks(pickSort),
      ]);
      setSummary(s);
      setPicks(p.items);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [pickSort]);

  useEffect(() => {
    void load();
  }, [load]);

  // App bumps dataEpoch after crawl success — refresh tracks/picks
  useEffect(() => {
    if (dataEpoch > 0) {
      setLocalCrawlMsg(crawlMsg || "更新完成，赛道数据已刷新");
      void load();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only react to epoch bumps
  }, [dataEpoch]);

  useEffect(() => {
    const busy =
      crawlBusy ||
      !!crawlStatus?.busy ||
      crawlStatus?.current_job?.status === "queued" ||
      crawlStatus?.current_job?.status === "running";
    if (busy) {
      wasBusy.current = true;
      if (!localCrawlMsg) setLocalCrawlMsg("爬取进行中…");
      return;
    }
    if (wasBusy.current) {
      wasBusy.current = false;
      const last = crawlStatus?.last_job;
      if (last?.status === "failed") {
        setLocalCrawlMsg(last.error || crawlMsg || "爬取失败，请查看侧栏状态");
      } else if (crawlMsg) {
        setLocalCrawlMsg(crawlMsg);
      }
    }
  }, [
    crawlBusy,
    crawlStatus?.busy,
    crawlStatus?.current_job?.status,
    crawlStatus?.last_job,
    crawlMsg,
    localCrawlMsg,
  ]);

  const runUpdate = useCallback(async () => {
    setLocalCrawlMsg(null);
    setError(null);
    if (!onTriggerCrawl) {
      setLocalCrawlMsg("请使用左侧栏「立即更新」拉取数据");
      return;
    }
    try {
      setLocalCrawlMsg("已触发全平台爬取，完成后自动刷新本页…");
      wasBusy.current = true;
      await onTriggerCrawl();
    } catch (e) {
      setLocalCrawlMsg(e instanceof Error ? e.message : String(e));
      wasBusy.current = false;
    }
  }, [onTriggerCrawl]);

  const generateThesis = useCallback(async (tags?: string[]) => {
    setThesisLoading(true);
    setShowThesis(true);
    try {
      setThesis(await api.investThesis(tags));
    } catch (e) {
      setThesis({
        empty: false,
        message: e instanceof Error ? e.message : String(e),
        mode: "error",
        thesis: null,
      });
    } finally {
      setThesisLoading(false);
    }
  }, []);

  const updating =
    crawlBusy ||
    !!crawlStatus?.busy ||
    crawlStatus?.current_job?.status === "queued" ||
    crawlStatus?.current_job?.status === "running";

  if (loading && !summary) {
    return (
      <div className="panel">
        <p className="muted small" style={{ marginBottom: 12 }}>
          正在汇总真实库内赛道与代表作…
        </p>
        <SkeletonBlock rows={12} tall />
      </div>
    );
  }

  if (error && !summary) {
    return (
      <div className="panel">
        <EmptyState
          title="投资机会加载失败"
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

  if (!summary || summary.empty) {
    const sampleN = summary?.sample?.games ?? 0;
    return (
      <div className="panel">
        <EmptyState
          title={sampleN > 0 ? "赛道样本还不够" : "数据还太少"}
          hint={
            summary?.message ??
            (sampleN > 0
              ? `库里已有 ${sampleN} 款游戏，但带玩法标签的组合仍不足。请再点「立即更新」，优先爬 Steam / Epic / TapTap。`
              : "点击下方「立即更新」或侧栏同名按钮，拉取 Steam / Epic / TapTap 真实数据。不会造假数据。")
          }
          action={
            <div className="btn-row">
              <button
                type="button"
                className="btn"
                disabled={updating}
                onClick={() => void runUpdate()}
              >
                {updating ? "更新中…" : "立即更新"}
              </button>
              <button type="button" className="btn ghost" onClick={() => void load()}>
                仅刷新
              </button>
              {onNavigate ? (
                <button
                  type="button"
                  className="btn ghost"
                  onClick={() => onNavigate({ view: "data" })}
                >
                  看数据管理
                </button>
              ) : null}
            </div>
          }
        />
        <p className="muted small">{freshnessLabel(crawlStatus ?? null)}</p>
        {localCrawlMsg || crawlMsg ? (
          <p className="crawl-msg muted">{localCrawlMsg || crawlMsg}</p>
        ) : null}
      </div>
    );
  }

  const why = summary.why_now_summary;
  const newsChart = [...(why?.news_by_day ?? [])].reverse();
  const statusLine = localCrawlMsg || crawlMsg;
  const insufficientN = summary.tracks.filter((t) => t.insufficient).length;

  return (
    <div className="view-stack invest-board yc-board">
      <section className="panel hero-panel">
        <div className="panel-head">
          <div>
            <h2>今日结论</h2>
            <p className="hint">{summary.meaning}</p>
          </div>
          <div className="btn-row">
            <button
              type="button"
              className="btn"
              disabled={updating}
              onClick={() => void runUpdate()}
              title="触发 POST /api/crawl，完成后自动刷新赛道"
            >
              {updating ? "更新中…" : "立即更新"}
            </button>
            <button type="button" className="btn ghost" onClick={() => void load()}>
              刷新
            </button>
          </div>
        </div>
        <p className="freshness-line muted small">{freshnessLabel(crawlStatus ?? null)}</p>
        {statusLine ? <p className="crawl-msg muted small">{statusLine}</p> : null}
        {updating ? (
          <p className="crawl-progress muted small">
            爬虫进行中
            {crawlStatus?.current_job?.id ? `（任务 ${crawlStatus.current_job.id}）` : ""}
            ，完成后会自动刷新本页。
          </p>
        ) : null}
        <p className="chart-meta muted small">
          来源：{summary.source} · 样本 {summary.sample.games} 款游戏 ·{" "}
          {shortDate(summary.as_of)}
          {insufficientN > 0 ? ` · ${insufficientN} 条赛道样本偏少` : ""}
        </p>
        <div className="hero-grid">
          {summary.hero_cards.map((card) => (
            <article key={card.title} className="hero-card">
              <span className="hero-icon">{card.icon}</span>
              <h3>{card.title}</h3>
              <p className="hero-summary">{card.summary}</p>
              <p className="hero-meaning">💡 {card.meaning}</p>
              <ConfidenceBadge level={card.confidence} />
            </article>
          ))}
        </div>
      </section>

      <section className="panel">
        <h2>值得看的赛道</h2>
        <p className="section-meaning">
          点击一行展开代表作，并可跳转目录 / 排行 / 买量。已过滤平台功能垃圾标签。
        </p>
        {summary.tracks.length === 0 ? (
          <EmptyState
            title="赛道数据不足"
            hint="需要更多带玩法标签的游戏。请点「立即更新」优先爬 Steam（带 genre）与 Epic / TapTap。"
            action={
              <div className="btn-row">
                <button
                  type="button"
                  className="btn"
                  disabled={updating}
                  onClick={() => void runUpdate()}
                >
                  {updating ? "更新中…" : "立即更新"}
                </button>
                {onNavigate ? (
                  <button
                    type="button"
                    className="btn ghost"
                    onClick={() => onNavigate({ view: "combos" })}
                  >
                    去类型实验室
                  </button>
                ) : null}
              </div>
            }
          />
        ) : (
          <div className="track-list">
            {summary.tracks.map((t) => (
              <TrackRow
                key={t.label}
                track={t}
                expanded={openTrack === t.label}
                onToggle={() =>
                  setOpenTrack((cur) => (cur === t.label ? null : t.label))
                }
                nav={nav}
              />
            ))}
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>具体游戏清单</h2>
            <p className="section-meaning">真实库内游戏，附带「为什么出现在这」的白话理由</p>
          </div>
          <div className="seg" role="group" aria-label="筛选">
            {(
              [
                ["opportunity", "高口碑低竞争"],
                ["new", "新品"],
                ["cross_platform", "跨平台"],
                ["all", "全部"],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={`seg-btn${pickSort === id ? " on" : ""}`}
                onClick={() => setPickSort(id)}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        {picks.length === 0 ? (
          <EmptyState
            title="暂无推荐"
            hint="样本不足：先点「立即更新」多爬几次，或换「全部」筛选。不会用假游戏凑数。"
            action={
              <button
                type="button"
                className="btn"
                disabled={updating}
                onClick={() => void runUpdate()}
              >
                {updating ? "更新中…" : "立即更新"}
              </button>
            }
          />
        ) : (
          <ul className="pick-grid">
            {picks.map((p) => (
              <PickCard key={`${p.id}-${p.pick_type}`} pick={p} />
            ))}
          </ul>
        )}
      </section>

      <section className="panel">
        <h2>为什么现在是窗口期</h2>
        <p className="section-meaning">{why?.meaning}</p>
        {newsChart.length > 1 ? (
          <div className="chart-box h-160">
            <ResponsiveContainer>
              <BarChart data={newsChart}>
                <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
                <XAxis dataKey="day" stroke={CHART_AXIS} tick={{ fontSize: 10 }} />
                <YAxis stroke={CHART_AXIS} allowDecimals={false} width={28} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="n" name="资讯条数" fill="#38bdf8" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
            <span className="chart-caption">近两周资讯入库量（越多说明市场在动）</span>
          </div>
        ) : null}
        {(why?.timeline?.length ?? 0) === 0 ? (
          <EmptyState title="时间信号还少" hint="限免、打折、榜单变动需要多次爬取才有对比" />
        ) : (
          <ul className="timeline-list">
            {(why?.timeline ?? []).map((e, i) => (
              <li key={`${e.day}-${i}`}>
                <span className="tl-icon">{e.icon}</span>
                <div>
                  <strong>{e.title}</strong>
                  <div className="muted small">
                    {e.day} · {e.label}
                    {e.detail ? ` · ${e.detail}` : ""}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
        {why?.taptap_note ? (
          <p className="muted small">{why.taptap_note}</p>
        ) : null}
      </section>

      <section className="panel thesis-collapsed">
        <button
          type="button"
          className="btn ghost"
          onClick={() => setShowThesis((v) => !v)}
        >
          {showThesis ? "收起详细分析" : "展开详细分析（品类 Thesis）"}
        </button>
        {showThesis ? (
          <div className="thesis-expand">
            <div className="panel-head">
              <p className="hint">基于真实统计生成的深度短文，供进一步研究</p>
              <button
                type="button"
                className="btn"
                disabled={thesisLoading}
                onClick={() => void generateThesis()}
              >
                {thesisLoading ? "生成中…" : "生成 Thesis"}
              </button>
            </div>
            {thesisLoading ? <SkeletonBlock rows={4} /> : null}
            {!thesisLoading && thesis?.thesis ? (
              <pre className="thesis-text">{thesis.thesis}</pre>
            ) : null}
            {!thesisLoading && thesis && !thesis.thesis ? (
              <EmptyState title="未能生成" hint={thesis.message ?? "样本不足"} />
            ) : null}
            {!thesis && !thesisLoading ? (
              <p className="muted">点击上方按钮生成；也可在类型实验室选标签后生成。</p>
            ) : null}
          </div>
        ) : null}
      </section>

      <footer className="panel risk-panel footer-small">
        <p className="muted small">{(summary.risk_notes ?? []).join(" ")}</p>
      </footer>
    </div>
  );
}
