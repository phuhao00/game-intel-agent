import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  api,
  INDUSTRY_CATEGORIES,
  shortDateTime,
  type IndustryAnalysis,
  type IndustryCompanyItem,
  type IndustryDigestItem,
  type IndustryNewsItem,
  type IndustryPulse,
  type IndustryEnrichStatus,
  type IndustryStatus,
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

type TabId = "producer" | "direction" | "company" | "all";
type LangMode = "zh" | "en" | "both";
const LANG_STORAGE_KEY = "industry-lang-mode";

const LANG_ITEMS: { id: LangMode; label: string }[] = [
  { id: "zh", label: "中文" },
  { id: "en", label: "English" },
  { id: "both", label: "双语" },
];

function loadLangMode(): LangMode {
  try {
    const v = localStorage.getItem(LANG_STORAGE_KEY);
    if (v === "zh" || v === "en" || v === "both") return v;
  } catch {
    /* ignore */
  }
  return "zh";
}

function isPendingTranslation(n: IndustryNewsItem): boolean {
  return n.translation_status === "pending" || n.translation_status === "failed";
}

function NewsTitle({
  item,
  langMode,
  className,
}: {
  item: IndustryNewsItem;
  langMode: LangMode;
  className?: string;
}) {
  const titleEn = item.title;
  const titleZh = item.title_zh;
  if (langMode === "en") {
    return <span className={className}>{titleEn}</span>;
  }
  if (langMode === "zh") {
    return <span className={className}>{titleZh || titleEn}</span>;
  }
  return (
    <span className={className}>
      <span>{titleZh || titleEn}</span>
      {titleEn && titleZh && titleEn !== titleZh ? (
        <span className="news-title-en muted small">{titleEn}</span>
      ) : null}
    </span>
  );
}

function NewsSummary({ item, langMode }: { item: IndustryNewsItem; langMode: LangMode }) {
  const summaryEn = item.summary;
  const summaryZh = item.summary_zh;
  if (langMode === "en") {
    return summaryEn ? <p className="muted small news-summary">{summaryEn}</p> : null;
  }
  if (langMode === "zh") {
    const text = summaryZh || summaryEn;
    return text ? <p className="muted small news-summary">{text}</p> : null;
  }
  const primary = summaryZh || summaryEn;
  if (!primary) return null;
  return (
    <div className="news-summary-block">
      <p className="muted small news-summary">{primary}</p>
      {summaryEn && summaryZh && summaryEn !== summaryZh ? (
        <p className="muted small news-summary-en">{summaryEn}</p>
      ) : null}
    </div>
  );
}

function NewsList({
  items,
  categoryMeta,
  langMode,
}: {
  items: IndustryNewsItem[];
  categoryMeta?: Record<string, string>;
  langMode: LangMode;
}) {
  if (items.length === 0) {
    return <EmptyState title="暂无资讯" hint="点击「刷新行业情报」从 RSS 抓取最新内容" />;
  }
  return (
    <ul className="news-list">
      {items.map((n) => {
        const pending = langMode !== "en" && isPendingTranslation(n) && !n.title_zh && !n.summary_zh;
        return (
          <li key={n.id} className="news-item">
            <div className="news-head">
              {n.url ? (
                <a href={n.url} target="_blank" rel="noreferrer" className="news-title">
                  <NewsTitle item={n} langMode={langMode} />
                </a>
              ) : (
                <span className="news-title">
                  <NewsTitle item={n} langMode={langMode} />
                </span>
              )}
              <span className="chip soft">{categoryLabel(n.category, categoryMeta)}</span>
              {pending ? <span className="chip warn">待翻译</span> : null}
              {n.translation_status === "failed" ? (
                <span className="chip warn">翻译失败</span>
              ) : null}
            </div>
            <NewsSummary item={n} langMode={langMode} />
            {n.analysis_zh && langMode !== "en" ? (
              <p className="small industry-analysis-line">💡 {n.analysis_zh}</p>
            ) : null}
            {n.tags && n.tags.length > 0 ? (
              <div className="industry-keywords" style={{ marginTop: 4 }}>
                {n.tags.map((t) => (
                  <span key={t} className="chip soft">
                    {t}
                  </span>
                ))}
              </div>
            ) : null}
            <span className="muted small">{shortDateTime(n.published_at ?? n.captured_at)}</span>
          </li>
        );
      })}
    </ul>
  );
}

const TAB_ITEMS: { id: TabId; label: string }[] = [
  { id: "producer", label: "制作人动向" },
  { id: "direction", label: "方向实验" },
  { id: "company", label: "公司战略" },
  { id: "all", label: "全部" },
];

function categoryLabel(id: string, meta?: Record<string, string>) {
  return meta?.[id] ?? INDUSTRY_CATEGORIES.find((c) => c.id === id)?.label ?? id;
}

function CompanyList({ items }: { items: IndustryCompanyItem[] }) {
  if (items.length === 0) {
    return <EmptyState title="暂无公司动向" hint="抓取后会按实体名称匹配公司相关新闻" />;
  }
  return (
    <ul className="news-list">
      {items.map((n, i) => (
        <li key={`${n.url ?? n.title}-${i}`} className="news-item">
          <div className="news-head">
            {n.url ? (
              <a href={n.url} target="_blank" rel="noreferrer" className="news-title">
                {n.title}
              </a>
            ) : (
              <span className="news-title">{n.title}</span>
            )}
            {n.entities.length > 0 ? (
              <span className="chip soft">{n.entities.join(" · ")}</span>
            ) : null}
          </div>
          {n.summary ? <p className="muted small news-summary">{n.summary}</p> : null}
          <span className="muted small">{shortDateTime(n.published_at ?? n.captured_at)}</span>
        </li>
      ))}
    </ul>
  );
}

export function IndustryPanel() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabId>("producer");
  const [keyword, setKeyword] = useState("");
  const [keywordApplied, setKeywordApplied] = useState("");

  const [metaDisclaimer, setMetaDisclaimer] = useState("");
  const [categoryMeta, setCategoryMeta] = useState<Record<string, string>>({});
  const [feedCount, setFeedCount] = useState(0);

  const [pulse, setPulse] = useState<IndustryPulse | null>(null);
  const [news, setNews] = useState<IndustryNewsItem[]>([]);
  const [newsTotal, setNewsTotal] = useState(0);
  const [companies, setCompanies] = useState<IndustryCompanyItem[]>([]);
  const [status, setStatus] = useState<IndustryStatus | null>(null);
  const [digests, setDigests] = useState<IndustryDigestItem[]>([]);
  const [analysis, setAnalysis] = useState<IndustryAnalysis | null>(null);

  const [refreshBusy, setRefreshBusy] = useState(false);
  const [refreshMsg, setRefreshMsg] = useState<string | null>(null);
  const [enrichBusy, setEnrichBusy] = useState(false);
  const [enrichMsg, setEnrichMsg] = useState<string | null>(null);
  const [enrichStatus, setEnrichStatus] = useState<IndustryEnrichStatus | null>(null);
  const [langMode, setLangMode] = useState<LangMode>(loadLangMode);

  const setLang = (mode: LangMode) => {
    setLangMode(mode);
    try {
      localStorage.setItem(LANG_STORAGE_KEY, mode);
    } catch {
      /* ignore */
    }
  };

  const loadCore = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const results = await Promise.allSettled([
        api.industryMeta(),
        api.industryPulse(14),
        api.industryStatus(),
        api.industryDigest(),
        api.industryAnalysis(7),
        api.industryEnrichStatus(),
      ]);
      const pick = <T,>(idx: number, fallback: T): T =>
        results[idx].status === "fulfilled" ? (results[idx] as PromiseFulfilledResult<T>).value : fallback;

      const failures = results
        .map((r, i) =>
          r.status === "rejected"
            ? ["meta", "pulse", "status", "digest", "analysis", "enrich"][i]
            : null,
        )
        .filter(Boolean);
      if (failures.length === results.length) {
        const firstErr = (results.find((r) => r.status === "rejected") as PromiseRejectedResult | undefined)
          ?.reason;
        throw firstErr instanceof Error ? firstErr : new Error(String(firstErr ?? "加载失败"));
      }
      if (failures.length > 0) {
        setError(`部分数据加载失败：${failures.join("、")}`);
      }

      setMetaDisclaimer(pick(0, { disclaimer: "", categories: {}, feed_count: 0, source: "" }).disclaimer);
      setCategoryMeta(pick(0, { disclaimer: "", categories: {}, feed_count: 0, source: "" }).categories);
      setFeedCount(pick(0, { disclaimer: "", categories: {}, feed_count: 0, source: "" }).feed_count);
      setPulse(pick(1, null));
      setStatus(pick(2, null));
      setDigests(pick(3, { items: [], digest_date: "", category: "all" }).items);
      setAnalysis(pick(4, null));
      setEnrichStatus(pick(5, null));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  const loadTabData = useCallback(async (activeTab: TabId, q: string) => {
    try {
      if (activeTab === "company") {
        const res = await api.industryCompanies(30);
        setCompanies(res.items);
        setNews([]);
        setNewsTotal(0);
        return;
      }
      const res = await api.industryNews({
        category: activeTab === "all" ? undefined : activeTab,
        q: q || undefined,
        days: 30,
        limit: 50,
      });
      setNews(res.items);
      setNewsTotal(res.total);
      setCompanies([]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    void loadCore();
  }, [loadCore]);

  useEffect(() => {
    if (loading) return;
    void loadTabData(tab, keywordApplied);
  }, [loading, tab, keywordApplied, loadTabData]);

  const refreshStatus = useCallback(async () => {
    try {
      const s = await api.industryStatus();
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
        const busy =
          s.busy ||
          s.current_job?.status === "queued" ||
          s.current_job?.status === "running";
        if (!busy) {
          setRefreshBusy(false);
          const last = s.last_job;
          if (last?.status === "failed") {
            setRefreshMsg(last.error || "更新失败");
          } else           if (last?.status === "success") {
            setRefreshMsg("行业情报已更新，正在生成翻译分析…");
            await loadCore();
            await loadTabData(tab, keywordApplied);
            try {
              await api.industryEnrich(false, { processAll: true, limit: 50 });
              setEnrichBusy(true);
              setEnrichMsg("翻译分析已排队");
            } catch {
              /* enrich may already be running from post_refresh hook */
            }
          }
        }
      })();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [refreshBusy, refreshStatus, loadCore, loadTabData, tab, keywordApplied]);

  useEffect(() => {
    if (!enrichBusy) return;
    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const s = await api.industryEnrichStatus();
          setEnrichStatus(s);
          const busy =
            s.busy ||
            s.current_job?.status === "queued" ||
            s.current_job?.status === "running";
          if (!busy) {
            setEnrichBusy(false);
            const last = s.last_job;
            if (last?.status === "success") {
              setEnrichMsg("翻译分析完成");
              await loadCore();
              await loadTabData(tab, keywordApplied);
            } else if (last?.status === "failed") {
              setEnrichMsg(last.error || "分析失败");
            }
          }
        } catch {
          /* ignore poll errors */
        }
      })();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [enrichBusy, loadCore, loadTabData, tab, keywordApplied]);

  const triggerEnrich = async (opts: { retryFailed?: boolean } = {}) => {
    setEnrichMsg(null);
    setEnrichBusy(true);
    try {
      await api.industryEnrich(false, {
        retryFailed: opts.retryFailed,
        processAll: !opts.retryFailed,
        limit: opts.retryFailed ? undefined : 50,
      });
      setEnrichMsg(opts.retryFailed ? "正在重试失败条目…" : "已排队，正在翻译与分析…");
    } catch (e) {
      setEnrichBusy(false);
      setEnrichMsg(e instanceof Error ? e.message : String(e));
    }
  };

  const triggerRefresh = async () => {
    setRefreshMsg(null);
    setRefreshBusy(true);
    try {
      await api.industryRefresh(false);
      setRefreshMsg("已排队，正在抓取 RSS…");
      await refreshStatus();
    } catch (e) {
      setRefreshBusy(false);
      setRefreshMsg(e instanceof Error ? e.message : String(e));
    }
  };

  const pulseChartData = useMemo(() => {
    if (!pulse) return [];
    return INDUSTRY_CATEGORIES.map((c) => ({
      name: c.label,
      count: pulse.counts[c.id] ?? 0,
    })).filter((d) => d.count > 0);
  }, [pulse]);

  if (loading) {
    return (
      <div className="panel">
        <SkeletonBlock rows={12} tall />
      </div>
    );
  }

  if (error && !pulse && !status) {
    return (
      <div className="panel">
        <p className="error-text">加载失败：{error}</p>
        <button type="button" className="btn" onClick={() => void loadCore()}>
          重试
        </button>
      </div>
    );
  }

  const translationStats = enrichStatus?.translation_stats;
  const failedCount = translationStats?.failed ?? 0;

  return (
    <div className="ua-panel industry-panel">
      {error ? <p className="error-text small">{error}</p> : null}
      <div className="ua-header-banner">
        <div>
          <strong>行业情报 · 制作人动向</strong>
          <p className="muted small">
            {metaDisclaimer || "资讯来自公开 RSS / 官方新闻源。"} · {feedCount} 个数据源
          </p>
          {translationStats ? (
            <p className="muted small industry-enrich-stats">
              翻译进度：{translationStats.done} 已完成 · {translationStats.pending + translationStats.none} 待处理
              {failedCount > 0 ? ` · ${failedCount} 失败` : ""}
              {translationStats.skipped > 0 ? ` · ${translationStats.skipped} 跳过` : ""}
            </p>
          ) : null}
        </div>
        <div className="ua-refresh-box">
          <div className="seg industry-lang-seg" role="group" aria-label="显示语言">
            {LANG_ITEMS.map((l) => (
              <button
                key={l.id}
                type="button"
                className={`seg-btn${langMode === l.id ? " on" : ""}`}
                onClick={() => setLang(l.id)}
              >
                {l.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            className="btn"
            disabled={refreshBusy || status?.busy}
            onClick={() => void triggerRefresh()}
          >
            {refreshBusy || status?.busy ? "更新中…" : "刷新行业情报"}
          </button>
          <button
            type="button"
            className="btn ghost"
            disabled={enrichBusy}
            onClick={() => void triggerEnrich()}
          >
            {enrichBusy ? "分析中…" : "生成分析"}
          </button>
          {failedCount > 0 ? (
            <button
              type="button"
              className="btn ghost warn-btn"
              disabled={enrichBusy}
              onClick={() => void triggerEnrich({ retryFailed: true })}
            >
              重新翻译 ({failedCount})
            </button>
          ) : null}
          <div className="muted small">
            <div>上次更新：{shortDateTime(status?.last_success_at ?? status?.last_job?.finished_at ?? null)}</div>
            <div>
              定时：
              {status?.schedule_enabled
                ? `每 ${status.interval_hours} 小时`
                : "已关闭"}
              {status?.next_run_at ? ` · 下次 ${shortDateTime(status.next_run_at)}` : ""}
            </div>
            {enrichStatus?.model ? <div>模型：{enrichStatus.model}</div> : null}
            {refreshMsg ? <div className="crawl-msg">{refreshMsg}</div> : null}
            {enrichMsg ? <div className="crawl-msg">{enrichMsg}</div> : null}
          </div>
        </div>
      </div>

      {pulse ? (
        <section className="panel ua-section">
          <h2>行业脉搏（近 {pulse.days} 天）</h2>
          <p className="muted small">
            共 {pulse.total} 条 · 更新于 {shortDateTime(pulse.as_of)}
          </p>
          <section className="stats">
            {INDUSTRY_CATEGORIES.map((c) => (
              <div key={c.id} className="stat">
                <div className="label">{categoryLabel(c.id, categoryMeta)}</div>
                <div className="value">{pulse.counts[c.id] ?? 0}</div>
              </div>
            ))}
          </section>
          {pulseChartData.length > 0 ? (
            <div className="chart-box h-220" style={{ marginTop: 16 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={pulseChartData} margin={{ left: 8, right: 16, top: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={CHART_GRID} />
                  <XAxis dataKey="name" stroke={CHART_AXIS} fontSize={11} />
                  <YAxis stroke={CHART_AXIS} fontSize={11} allowDecimals={false} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Bar dataKey="count" fill="#a78bfa" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : null}
          {pulse.hot_keywords.length > 0 ? (
            <div className="industry-keywords">
              <span className="muted small">热词：</span>
              {pulse.hot_keywords.slice(0, 12).map((k) => (
                <button
                  key={k.term}
                  type="button"
                  className="chip soft linkish"
                  onClick={() => {
                    setKeyword(k.term);
                    setKeywordApplied(k.term);
                    setTab("all");
                  }}
                >
                  {k.term} ({k.count})
                </button>
              ))}
            </div>
          ) : null}
        </section>
      ) : null}

      {digests.length > 0 ? (
        <section className="panel ua-section">
          <h2>每日摘要</h2>
          <p className="muted small">近 24 小时各分类归纳 · {digests[0]?.digest_date}</p>
          <div className="industry-digest-grid">
            {digests.map((d) => (
              <article key={d.category} className="industry-digest-card panel">
                <div className="panel-head">
                  <strong>{categoryLabel(d.category, categoryMeta)}</strong>
                  <span className="chip soft">{d.item_count} 条</span>
                </div>
                {langMode === "en" ? null : d.summary_zh ? <p className="small">{d.summary_zh}</p> : null}
                {d.highlights.length > 0 ? (
                  <ul className="muted small" style={{ marginTop: 8, paddingLeft: 16 }}>
                    {d.highlights.slice(0, 4).map((h) => (
                      <li key={h.news_id}>
                        {h.url ? (
                          <a href={h.url} target="_blank" rel="noreferrer">
                            {langMode === "en" ? h.title : h.title}
                          </a>
                        ) : (
                          h.title
                        )}
                        {langMode === "both" && h.analysis ? (
                          <span className="muted small digest-analysis-en"> — {h.analysis}</span>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </article>
            ))}
          </div>
        </section>
      ) : null}

      {analysis && analysis.total > 0 ? (
        <section className="panel ua-section">
          <h2>周报简析（近 {analysis.days} 天）</h2>
          <p className="small">{analysis.brief_zh}</p>
          <p className="muted small">
            已翻译 {analysis.enriched_done} 条 · 模式 {analysis.llm === "ok" ? "LLM" : "模板"}
          </p>
        </section>
      ) : null}

      <section className="panel ua-section">
        <div className="panel-head">
          <div>
            <h2>资讯列表</h2>
            <p className="hint">制作人 · 方向实验 · 公司战略 · 来自 industry_intel 爬虫</p>
          </div>
          {tab !== "company" ? <span className="chip soft">{newsTotal} 条</span> : null}
        </div>

        <div className="seg" role="group" aria-label="分类" style={{ marginBottom: 12 }}>
          {TAB_ITEMS.map((t) => (
            <button
              key={t.id}
              type="button"
              className={`seg-btn${tab === t.id ? " on" : ""}`}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </div>

        {tab !== "company" ? (
          <div className="search" style={{ marginBottom: 12 }}>
            <input
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") setKeywordApplied(keyword.trim());
              }}
              placeholder="搜索标题 / 摘要"
              aria-label="搜索行业资讯"
            />
            <button type="button" className="btn" onClick={() => setKeywordApplied(keyword.trim())}>
              搜索
            </button>
            {keywordApplied ? (
              <button
                type="button"
                className="btn ghost"
                onClick={() => {
                  setKeyword("");
                  setKeywordApplied("");
                }}
              >
                清除
              </button>
            ) : null}
          </div>
        ) : null}

        {tab === "company" ? (
          <CompanyList items={companies} />
        ) : (
          <NewsList items={news} categoryMeta={categoryMeta} langMode={langMode} />
        )}
      </section>
    </div>
  );
}
