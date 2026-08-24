import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  api,
  shortDateTime,
  type UaNewsItem,
  type UaPlatform,
  type UaRecommendation,
  type UaStatus,
  type UaTrend,
} from "./api";
import { EmptyState, SkeletonBlock } from "./feedback";

const TOOLTIP_STYLE = {
  background: "#0f172a",
  border: "1px solid rgba(148,163,184,0.2)",
  borderRadius: 8,
  fontSize: 12,
};
const CHART_GRID = "rgba(148,163,184,0.14)";
const CHART_AXIS = "#94a3b8";
const PIE_COLORS = ["#66c0f4", "#16c5a3", "#f59e0b", "#a78bfa", "#f87171", "#2dd4bf"];

const CHECKLIST_KEY = "gi-ua-checklist-v1";

const CHECKLIST_ITEMS = [
  { id: "ltv_cpi", label: "已建立 LTV/CPI 回收模型（D1/D7/D30）" },
  { id: "mmp", label: "已接入 MMP 归因（Adjust / AppsFlyer / Firebase 等）" },
  { id: "creative", label: "素材迭代节奏 ≥ 每周 3–5 条新创意" },
  { id: "store_page", label: "商店页 / 落地页 A/B 测试已上线" },
  { id: "skan", label: "iOS SKAN / 隐私沙盒方案已评估" },
  { id: "cohort", label: "分渠道 cohort 留存与付费已对齐" },
  { id: "incrementality", label: "增量测试或媒体侧报表交叉验证" },
  { id: "budget_cap", label: "日预算上限与止损规则已设定" },
];

type ChecklistState = Record<string, boolean>;

function loadChecklist(): ChecklistState {
  try {
    const raw = localStorage.getItem(CHECKLIST_KEY);
    if (!raw) return {};
    return JSON.parse(raw) as ChecklistState;
  } catch {
    return {};
  }
}

function saveChecklist(state: ChecklistState) {
  localStorage.setItem(CHECKLIST_KEY, JSON.stringify(state));
}

function parseTagsFromUrl(): string[] {
  const params = new URLSearchParams(window.location.search);
  const raw = params.get("tags");
  if (!raw) return [];
  return raw.split(",").map((t) => t.trim()).filter(Boolean);
}

export function UaPanel({ seedTags }: { seedTags?: string[] } = {}) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [platforms, setPlatforms] = useState<UaPlatform[]>([]);
  const [platformDisclaimer, setPlatformDisclaimer] = useState("");
  const [trends, setTrends] = useState<UaTrend[]>([]);
  const [trendDisclaimer, setTrendDisclaimer] = useState("");
  const [trendPeriod, setTrendPeriod] = useState("");
  const [news, setNews] = useState<UaNewsItem[]>([]);
  const [status, setStatus] = useState<UaStatus | null>(null);

  const [tagInput, setTagInput] = useState("");
  const [activeTags, setActiveTags] = useState<string[]>([]);
  const [recommendations, setRecommendations] = useState<UaRecommendation[]>([]);
  const [bidDist, setBidDist] = useState<{ mode: string; count: number }[]>([]);
  const [recLoading, setRecLoading] = useState(false);

  const [checklist, setChecklist] = useState<ChecklistState>(loadChecklist);
  const [refreshBusy, setRefreshBusy] = useState(false);
  const [refreshMsg, setRefreshMsg] = useState<string | null>(null);

  const loadCore = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [platRes, trendRes, newsRes, statusRes] = await Promise.all([
        api.uaPlatforms(),
        api.uaTrends(),
        api.uaNews(24),
        api.uaStatus(),
      ]);
      setPlatforms(platRes.platforms);
      setPlatformDisclaimer(platRes.disclaimer);
      setTrends(trendRes.trends);
      setTrendDisclaimer(trendRes.disclaimer);
      setTrendPeriod(trendRes.period);
      setNews(newsRes.items);
      setStatus(statusRes);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const fromSeed = seedTags?.filter(Boolean) ?? [];
    const urlTags = fromSeed.length ? fromSeed : parseTagsFromUrl();
    if (urlTags.length) {
      setActiveTags(urlTags);
      setTagInput(urlTags.join(", "));
    }
    void loadCore();
  }, [loadCore, seedTags]);

  const fetchRecommendations = useCallback(async (tags: string[]) => {
    setRecLoading(true);
    try {
      const res = await api.uaRecommendations(tags.length ? tags : undefined);
      setRecommendations(res.recommendations);
      setBidDist(res.bid_mode_distribution);
    } catch {
      setRecommendations([]);
      setBidDist([]);
    } finally {
      setRecLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchRecommendations(activeTags);
  }, [activeTags, fetchRecommendations]);

  const refreshStatus = useCallback(async () => {
    try {
      const s = await api.uaStatus();
      setStatus(s);
      return s;
    } catch {
      return null;
    }
  }, []);

  useEffect(() => {
    if (!refreshBusy) return;
    const timer = window.setInterval(() => {
      void (async () => {
        const s = await refreshStatus();
        if (!s) return;
        const busy = s.busy || s.current_job?.status === "queued" || s.current_job?.status === "running";
        if (!busy) {
          setRefreshBusy(false);
          const last = s.last_job;
          if (last?.status === "failed") {
            setRefreshMsg(last.error || "更新失败");
          } else if (last?.status === "success") {
            setRefreshMsg("买量资讯已更新");
            const newsRes = await api.uaNews(24);
            setNews(newsRes.items);
          }
        }
      })();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [refreshBusy, refreshStatus]);

  const applyTags = () => {
    const tags = tagInput
      .split(/[,，\s]+/)
      .map((t) => t.trim())
      .filter(Boolean);
    setActiveTags(tags);
  };

  const toggleCheck = (id: string) => {
    setChecklist((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      saveChecklist(next);
      return next;
    });
  };

  const triggerRefresh = async () => {
    setRefreshMsg(null);
    setRefreshBusy(true);
    try {
      await api.uaRefresh(false);
      setRefreshMsg("已排队，正在抓取 RSS…");
      await refreshStatus();
    } catch (e) {
      setRefreshBusy(false);
      setRefreshMsg(e instanceof Error ? e.message : String(e));
    }
  };

  const chartData = useMemo(
    () => recommendations.slice(0, 8).map((r) => ({ name: r.name.split(" ")[0], priority: r.priority })),
    [recommendations],
  );

  const checkedCount = CHECKLIST_ITEMS.filter((item) => checklist[item.id]).length;

  if (loading) {
    return (
      <div className="panel">
        <SkeletonBlock rows={12} tall />
      </div>
    );
  }

  if (error) {
    return (
      <div className="panel">
        <p className="error-text">加载失败：{error}</p>
        <button type="button" className="btn" onClick={() => void loadCore()}>
          重试
        </button>
      </div>
    );
  }

  return (
    <div className="ua-panel">
      <div className="ua-header-banner">
        <div>
          <strong>买量情报</strong>
          <p className="muted small">
            平台目录与趋势为规则配置；资讯来自公开 RSS 爬取。不含具体 spend 金额。
          </p>
        </div>
        <div className="ua-refresh-box">
          <button
            type="button"
            className="btn"
            disabled={refreshBusy || status?.busy}
            onClick={() => void triggerRefresh()}
          >
            {refreshBusy || status?.busy ? "更新中…" : "刷新买量资讯"}
          </button>
          <div className="muted small">
            <div>上次更新：{shortDateTime(status?.last_success_at ?? status?.last_job?.finished_at ?? null)}</div>
            <div>
              定时：
              {status?.schedule_enabled
                ? `每 ${status.interval_hours} 小时`
                : "已关闭"}
              {status?.next_run_at ? ` · 下次 ${shortDateTime(status.next_run_at)}` : ""}
            </div>
            {refreshMsg ? <div className="crawl-msg">{refreshMsg}</div> : null}
          </div>
        </div>
      </div>

      {/* Module A — Platform catalog */}
      <section className="panel ua-section">
        <h2>买量平台目录</h2>
        <p className="muted small">{platformDisclaimer}</p>
        <div className="ua-platform-grid">
          {platforms.map((p) => (
            <article key={p.id} className="ua-platform-card">
              <h3>{p.name}</h3>
              <div className="ua-card-meta">
                <span className="ua-tag">{p.regions.join(" · ")}</span>
                <span className="ua-tag bid">{(p.bid_modes || []).join(" / ")}</span>
              </div>
              <p className="ua-genres muted small">适用品类：{(p.genres || []).join("、")}</p>
              <p className="ua-summary">{p.summary}</p>
            </article>
          ))}
        </div>
      </section>

      {/* Module B — Trends */}
      <section className="panel ua-section">
        <h2>趋势与方向（{trendPeriod}）</h2>
        <p className="muted small">{trendDisclaimer}</p>
        <ul className="ua-trend-list">
          {trends.map((t) => (
            <li key={t.id}>
              <strong>{t.title}</strong>
              <span>{t.detail}</span>
            </li>
          ))}
        </ul>
      </section>

      {/* Module B sub — UA News */}
      <section className="panel ua-section">
        <h2>买量资讯</h2>
        <p className="muted small">
          来源：Game Developer / Mobile Dev Memo / 36氪 RSS（关键词过滤）· 存入 news_items
        </p>
        {news.length === 0 ? (
          <EmptyState title="暂无买量资讯" hint="点击右上角「刷新买量资讯」抓取 RSS" />
        ) : (
          <ul className="news-list">
            {news.map((n) => (
              <li key={n.id} className="news-item">
                <div className="news-head">
                  {n.url ? (
                    <a href={n.url} target="_blank" rel="noreferrer" className="news-title">
                      {n.title}
                    </a>
                  ) : (
                    <span className="news-title">{n.title}</span>
                  )}
                  <span className="muted small">{n.platform_id}</span>
                </div>
                {n.summary ? <p className="muted small news-summary">{n.summary}</p> : null}
                <span className="muted small">
                  {shortDateTime(n.published_at ?? n.captured_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Module C — Recommendations */}
      <section className="panel ua-section">
        <h2>品类 → 渠道推荐</h2>
        <p className="muted small">
          输入标签分析推荐渠道（可与类型实验室联动，URL 参数 ?tags=RPG,MMO）
        </p>
        <div className="ua-tag-input">
          <input
            value={tagInput}
            onChange={(e) => setTagInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") applyTags();
            }}
            placeholder="如 RPG, MMO, 二次元"
            aria-label="品类标签"
          />
          <button type="button" className="btn" onClick={applyTags}>
            分析
          </button>
          {activeTags.length > 0 ? (
            <div className="ua-active-tags">
              {activeTags.map((t) => (
                <span key={t} className="ua-tag active">
                  {t}
                </span>
              ))}
            </div>
          ) : null}
        </div>

        {recLoading ? (
          <SkeletonBlock rows={4} />
        ) : (
          <div className="ua-charts-row">
            <div className="chart-box">
              <h3 className="chart-title">推荐渠道优先级</h3>
              {chartData.length === 0 ? (
                <EmptyState title="无推荐数据" />
              ) : (
                <ResponsiveContainer width="100%" height={260}>
                  <BarChart data={chartData} layout="vertical" margin={{ left: 8, right: 16 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke={CHART_GRID} />
                    <XAxis type="number" stroke={CHART_AXIS} fontSize={11} />
                    <YAxis type="category" dataKey="name" width={72} stroke={CHART_AXIS} fontSize={11} />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Bar dataKey="priority" fill="#66c0f4" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
            <div className="chart-box">
              <h3 className="chart-title">出价模式分布（Top 5 渠道）</h3>
              {bidDist.length === 0 ? (
                <EmptyState title="无分布数据" />
              ) : (
                <ResponsiveContainer width="100%" height={260}>
                  <PieChart>
                    <Pie
                      data={bidDist}
                      dataKey="count"
                      nameKey="mode"
                      cx="50%"
                      cy="50%"
                      outerRadius={88}
                      label={({ mode, percent }) =>
                        `${mode} ${((percent ?? 0) * 100).toFixed(0)}%`
                      }
                    >
                      {bidDist.map((_, i) => (
                        <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend />
                  </PieChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>
        )}

        <div className="ua-rec-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>渠道</th>
                <th>优先级</th>
                <th>匹配分</th>
                <th>出价模式</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              {recommendations.slice(0, 6).map((r) => (
                <tr key={r.platform_id}>
                  <td>{r.name}</td>
                  <td>{r.priority}</td>
                  <td>{r.match_score}</td>
                  <td>{(r.bid_modes || []).join(", ")}</td>
                  <td className="muted small">{r.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Module D — Checklist */}
      <section className="panel ua-section">
        <h2>买量优化 Checklist</h2>
        <p className="muted small">
          本地勾选进度（localStorage）· 已完成 {checkedCount}/{CHECKLIST_ITEMS.length}
        </p>
        <ul className="ua-checklist">
          {CHECKLIST_ITEMS.map((item) => (
            <li key={item.id}>
              <label>
                <input
                  type="checkbox"
                  checked={!!checklist[item.id]}
                  onChange={() => toggleCheck(item.id)}
                />
                <span>{item.label}</span>
              </label>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
