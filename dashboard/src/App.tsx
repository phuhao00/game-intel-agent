import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import {
  api,
  formatPrice,
  PLATFORM_IDS,
  PLATFORM_NAMES,
  RANKING_CATEGORIES,
  shortDate,
  type CompareResult,
  type CrawlStatus,
  type GameRow,
  type HistoryPayload,
  type Mover,
  type NewsItem,
  type Overview,
  type PlatformFilter,
  type PlatformStat,
  type Prediction,
  type RangeDays,
  type RankingRow,
  type TagItem,
  type ViewNavTarget,
} from "./api";
import { DetailDrawer, ErrorPanel, PlatformBadge, SkeletonBlock } from "./feedback";
import {
  CatalogPanel,
  ComparePanel,
  HistoryPanel,
  NewsPanel,
  OverviewPanel,
  RankingsPanel,
  TagsPanel,
} from "./panels";
import { NAV, Sidebar, type ViewId } from "./Sidebar";

// 重面板按需分包：首屏只加载总览所需代码，切换视图时再拉取对应 chunk
const DataAdminPanel = lazy(() =>
  import("./dataAdmin").then((m) => ({ default: m.DataAdminPanel })),
);
const ComboLabPanel = lazy(() =>
  import("./comboLab").then((m) => ({ default: m.ComboLabPanel })),
);
const IndustryPanel = lazy(() =>
  import("./industryPanel").then((m) => ({ default: m.IndustryPanel })),
);
const InvestPanel = lazy(() =>
  import("./investPanel").then((m) => ({ default: m.InvestPanel })),
);
const UaPanel = lazy(() => import("./uaPanel").then((m) => ({ default: m.UaPanel })));
const MarketPanel = lazy(() =>
  import("./marketPanel").then((m) => ({ default: m.MarketPanel })),
);

function PanelFallback() {
  return (
    <div className="panel">
      <SkeletonBlock rows={8} tall />
    </div>
  );
}

type DashStatic = {
  overview: Overview;
  tags: TagItem[];
  predictions: Prediction[];
  predictNote: string;
  platforms: PlatformStat[];
  crossPrice: { title: string; platform: string; day: string; price: number }[];
  movers: Mover[];
};

export default function App() {
  const [view, setView] = useState<ViewId>("overview");
  const [platform, setPlatform] = useState<PlatformFilter>("all");
  const [rangeDays, setRangeDays] = useState<RangeDays>(30);
  const [keyword, setKeyword] = useState("");
  const [keywordApplied, setKeywordApplied] = useState("");

  const [boot, setBoot] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<string | null>(null);
  const [staticData, setStaticData] = useState<DashStatic | null>(null);

  const [news, setNews] = useState<NewsItem[]>([]);
  const [games, setGames] = useState<GameRow[]>([]);
  const [listLoading, setListLoading] = useState(false);

  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [compareId, setCompareId] = useState<number | null>(null);
  const [history, setHistory] = useState<HistoryPayload | null>(null);
  const [compareHistory, setCompareHistory] = useState<HistoryPayload | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);

  const [rankPlatform, setRankPlatform] = useState("steam");
  const [rankCat, setRankCat] = useState("featured");
  const [rankings, setRankings] = useState<RankingRow[]>([]);
  const [rankingAt, setRankingAt] = useState<string | null>(null);
  const [rankLoading, setRankLoading] = useState(false);

  const [compareQ, setCompareQ] = useState("艾尔登法环");
  const [compare, setCompare] = useState<CompareResult | null>(null);
  const [compareLoading, setCompareLoading] = useState(false);

  const [detail, setDetail] = useState<GameRow | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [crawlStatus, setCrawlStatus] = useState<CrawlStatus | null>(null);
  const [crawlBusy, setCrawlBusy] = useState(false);
  const [crawlMsg, setCrawlMsg] = useState<string | null>(null);
  const [uaSeedTags, setUaSeedTags] = useState<string[]>([]);
  const [comboSeedTags, setComboSeedTags] = useState<string[]>([]);
  const [comboSeedKey, setComboSeedKey] = useState(0);

  const loadBoot = useCallback(async () => {
    setBoot("loading");
    setError(null);
    try {
      const [overview, tags, predict, platforms, rankingsRes, movers] = await Promise.all([
        api.overview(),
        api.tags(),
        api.predict(),
        api.platforms(),
        api.rankings("steam", "featured"),
        api.movers(),
      ]);
      setStaticData({
        overview,
        tags: tags.items,
        predictions: predict.predictions,
        predictNote: predict.note,
        platforms: platforms.platforms,
        crossPrice: platforms.cross_price_series,
        movers: movers.movers,
      });
      setRankings(rankingsRes.rankings);
      setRankingAt(rankingsRes.snapshot_at);
      setBoot("ready");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBoot("error");
    }
  }, []);

  useEffect(() => {
    void loadBoot();
  }, [loadBoot, reloadKey]);

  const refreshCrawlStatus = useCallback(async () => {
    try {
      const s = await api.crawlStatus();
      setCrawlStatus(s);
      return s;
    } catch {
      return null;
    }
  }, []);

  useEffect(() => {
    if (boot !== "ready") return;
    void refreshCrawlStatus();
  }, [boot, refreshCrawlStatus, reloadKey]);

  useEffect(() => {
    if (boot !== "ready") return;
    const busy =
      crawlBusy ||
      crawlStatus?.busy ||
      crawlStatus?.current_job?.status === "queued" ||
      crawlStatus?.current_job?.status === "running";
    if (!busy) return;
    const timer = window.setInterval(() => {
      void (async () => {
        const s = await refreshCrawlStatus();
        if (!s) return;
        const stillBusy =
          s.busy ||
          s.current_job?.status === "queued" ||
          s.current_job?.status === "running";
        if (!stillBusy) {
          setCrawlBusy(false);
          const last = s.last_job;
          if (last?.status === "failed") {
            setCrawlMsg(last.error || "爬取失败");
          } else if (last?.status === "success") {
            setCrawlMsg(last.error ? `完成（${last.error}）` : "更新成功，已刷新数据");
            setReloadKey((k) => k + 1);
          }
        }
      })();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [boot, crawlBusy, crawlStatus?.busy, crawlStatus?.current_job?.status, refreshCrawlStatus]);

  useEffect(() => {
    if (boot !== "ready") return;
    let cancelled = false;
    setListLoading(true);
    const platformParam = platform === "all" ? undefined : platform;
    (async () => {
      try {
        const [newsRes, gamesRes] = await Promise.all([
          api.news({ limit: 24, platform: platformParam }),
          api.games({ platform: platformParam, q: keywordApplied || undefined, limit: 60 }),
        ]);
        if (cancelled) return;
        let items = newsRes.items;
        if (keywordApplied) {
          const q = keywordApplied.toLowerCase();
          items = items.filter(
            (n) =>
              n.title.toLowerCase().includes(q) ||
              (n.summary ?? "").toLowerCase().includes(q) ||
              (n.game_title ?? "").toLowerCase().includes(q),
          );
        }
        setNews(items);
        setGames(gamesRes.games);
        setSelectedId((prev) => {
          if (prev && gamesRes.games.some((g) => g.id === prev)) return prev;
          const firstPaid = gamesRes.games.find((g) => g.player_count || (g.price && !g.is_free));
          return firstPaid?.id ?? gamesRes.games[0]?.id ?? null;
        });
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : String(e));
          setBoot("error");
        }
      } finally {
        if (!cancelled) setListLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [boot, platform, keywordApplied]);

  useEffect(() => {
    if (!selectedId) {
      setHistory(null);
      return;
    }
    let cancelled = false;
    setHistoryLoading(true);
    api
      .history(selectedId, rangeDays)
      .then((h) => {
        if (!cancelled) setHistory(h);
      })
      .catch(() => {
        if (!cancelled) setHistory(null);
      })
      .finally(() => {
        if (!cancelled) setHistoryLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId, rangeDays]);

  useEffect(() => {
    if (!compareId) {
      setCompareHistory(null);
      return;
    }
    let cancelled = false;
    api
      .history(compareId, rangeDays)
      .then((h) => {
        if (!cancelled) setCompareHistory(h);
      })
      .catch(() => {
        if (!cancelled) setCompareHistory(null);
      });
    return () => {
      cancelled = true;
    };
  }, [compareId, rangeDays]);

  useEffect(() => {
    const cats = RANKING_CATEGORIES[rankPlatform];
    if (cats?.length && !cats.some((c) => c.id === rankCat)) {
      setRankCat(cats[0].id);
    }
  }, [rankPlatform, rankCat]);

  useEffect(() => {
    if (boot !== "ready") return;
    let cancelled = false;
    setRankLoading(true);
    api
      .rankings(rankPlatform, rankCat)
      .then((r) => {
        if (cancelled) return;
        setRankings(r.rankings);
        setRankingAt(r.snapshot_at);
      })
      .finally(() => {
        if (!cancelled) setRankLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [boot, rankPlatform, rankCat]);

  useEffect(() => {
    if (boot !== "ready") return;
    setCompareLoading(true);
    api
      .compare(compareQ)
      .then(setCompare)
      .catch(() => setCompare(null))
      .finally(() => setCompareLoading(false));
    // initial compare only
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [boot]);

  const filteredMovers = useMemo(() => {
    if (!staticData) return [];
    let list = staticData.movers;
    if (platform !== "all") list = list.filter((m) => m.platform === platform);
    if (keywordApplied) {
      const q = keywordApplied.toLowerCase();
      list = list.filter((m) => m.title.toLowerCase().includes(q));
    }
    return list;
  }, [staticData, platform, keywordApplied]);

  const applyKeyword = () => setKeywordApplied(keyword.trim());

  const navigateFromInvest = useCallback((target: ViewNavTarget) => {
    if (target.q) {
      setKeyword(target.q);
      setKeywordApplied(target.q);
    }
    if (target.tags?.length) {
      if (target.view === "ua") {
        setUaSeedTags(target.tags);
        const url = new URL(window.location.href);
        url.searchParams.set("tags", target.tags.join(","));
        window.history.replaceState({}, "", url.toString());
      }
      if (target.view === "combos") {
        setComboSeedTags(target.tags);
        setComboSeedKey((k) => k + 1);
        const url = new URL(window.location.href);
        url.searchParams.set("tags", target.tags.join(","));
        window.history.replaceState({}, "", url.toString());
      }
    }
    setView(target.view);
  }, []);

  const triggerCrawl = async () => {
    setCrawlMsg(null);
    setCrawlBusy(true);
    try {
      await api.crawlAll(false);
      setCrawlMsg("已排队，正在抓取…");
      await refreshCrawlStatus();
    } catch (e) {
      setCrawlBusy(false);
      setCrawlMsg(e instanceof Error ? e.message : String(e));
    }
  };

  const openGameDetail = (g: GameRow) => setDetail(g);

  const goHistoryFor = (id: number) => {
    setSelectedId(id);
    setView("history");
    setDetail(null);
  };

  const findGameByRanking = (row: RankingRow) => {
    if (row.game_id) {
      const byId = games.find((g) => g.id === row.game_id);
      if (byId) {
        setDetail(byId);
        return;
      }
    }
    const title = row.title || row.platform_id;
    const hit =
      games.find((g) => g.title === title) ||
      games.find((g) => g.title.includes(title) || title.includes(g.title));
    if (hit) {
      setDetail(hit);
      return;
    }
    setDetail({
      id: row.game_id ?? -1,
      title: row.title || row.platform_id,
      platform: row.platform || rankPlatform,
      price: row.price ?? null,
      original_price: row.original_price ?? null,
      discount_pct: row.discount_pct ?? null,
      is_free: row.is_free ? 1 : row.is_free === false ? 0 : null,
      score: row.score ?? null,
      review_label: row.review_label ?? null,
      player_count: null,
      store_url: row.store_url ?? null,
    });
  };

  if (boot === "error") {
    return (
      <ErrorPanel
        message={error ?? "未知错误"}
        onRetry={() => setReloadKey((k) => k + 1)}
      />
    );
  }

  if (boot === "loading" || !staticData) {
    return (
      <div className="shell loading-shell">
        <aside className="sidebar skeleton-side" />
        <main className="main">
          <div className="panel">
            <SkeletonBlock rows={10} tall />
          </div>
        </main>
      </div>
    );
  }

  return (
    <div className="shell">
      <Sidebar
        view={view}
        onViewChange={setView}
        crawlStatus={crawlStatus}
        crawlBusy={crawlBusy}
        crawlMsg={crawlMsg}
        onTriggerCrawl={() => void triggerCrawl()}
      />

      <div className="main">
        <header className="topbar">
          <div>
            <h1>{NAV.find((n) => n.id === view)?.label}</h1>
            <p className="lede">{NAV.find((n) => n.id === view)?.desc} · 筛选会同步更新列表与图表</p>
          </div>
          <div className="filters">
            {view === "data" ? (
              <p className="muted" style={{ margin: 0 }}>
                在此查看库统计、分页浏览并增删改查白名单表
              </p>
            ) : view === "combos" ? (
              <p className="muted" style={{ margin: 0 }}>
                多选标签分析共现 · 发现稀缺组合 · 收藏创新创意
              </p>
            ) : view === "market" ? (
              <p className="muted" style={{ margin: 0 }}>
                机会象限 · 品类供需 · 按角色给行动建议
              </p>
            ) : view === "invest" ? (
              <p className="muted" style={{ margin: 0 }}>
                白话结论 · 值得看的赛道 · 具体游戏 · 时间窗口
              </p>
            ) : view === "ua" ? (
              <p className="muted" style={{ margin: 0 }}>
                平台目录 · 趋势方向 · 品类推荐 · 买量资讯 · 优化清单
              </p>
            ) : view === "industry" ? (
              <p className="muted" style={{ margin: 0 }}>
                制作人动向 · 方向实验 · 公司战略 · 行业脉搏
              </p>
            ) : (
              <>
            <div className="seg" role="group" aria-label="平台">
              {(
                [
                  ["all", "全部"] as const,
                  ...PLATFORM_IDS.map(
                    (id) => [id, PLATFORM_NAMES[id]] as [typeof id, string],
                  ),
                ]
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  className={`seg-btn${platform === id ? " on" : ""}`}
                  onClick={() => setPlatform(id)}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="seg" role="group" aria-label="时间范围">
              {(
                [
                  [7, "7 天"],
                  [30, "30 天"],
                  [90, "90 天"],
                ] as const
              ).map(([days, label]) => (
                <button
                  key={days}
                  type="button"
                  className={`seg-btn${rangeDays === days ? " on" : ""}`}
                  onClick={() => setRangeDays(days)}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="search">
              <input
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") applyKeyword();
                }}
                placeholder="关键词筛选游戏 / 资讯"
                aria-label="关键词"
              />
              <button type="button" className="btn" onClick={applyKeyword}>
                筛选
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
              </>
            )}
          </div>
        </header>

        <div key={view} className="view-enter">
          <Suspense fallback={<PanelFallback />}>
          {view === "overview" ? (
            <OverviewPanel
              overview={staticData.overview}
              platforms={staticData.platforms}
              movers={filteredMovers}
              news={news}
              onOpenNews={() => setView("news")}
              onOpenMovers={() => setView("history")}
              onSelectGame={(id) => {
                setSelectedId(id);
                setView("history");
              }}
              onOpenInvest={() => setView("invest")}
            />
          ) : null}
          {view === "market" ? (
            <MarketPanel
              dataEpoch={reloadKey}
              onNavigate={navigateFromInvest}
              onTriggerCrawl={triggerCrawl}
              crawlBusy={crawlBusy || !!crawlStatus?.busy}
            />
          ) : null}
          {view === "invest" ? (
            <InvestPanel
              onTriggerCrawl={triggerCrawl}
              crawlBusy={crawlBusy || !!crawlStatus?.busy}
              crawlMsg={crawlMsg}
              crawlStatus={crawlStatus}
              dataEpoch={reloadKey}
              onNavigate={navigateFromInvest}
            />
          ) : null}
          {view === "ua" ? <UaPanel seedTags={uaSeedTags} /> : null}
          {view === "industry" ? <IndustryPanel /> : null}
          {view === "news" ? <NewsPanel news={news} loading={listLoading} /> : null}
          {view === "history" ? (
            <HistoryPanel
              games={games}
              selectedId={selectedId}
              compareId={compareId}
              onSelect={setSelectedId}
              onCompare={setCompareId}
              history={history}
              compareHistory={compareHistory}
              historyLoading={historyLoading || listLoading}
            />
          ) : null}
          {view === "tags" ? (
            <TagsPanel
              tags={staticData.tags}
              predictions={staticData.predictions}
              predictNote={staticData.predictNote}
              platforms={staticData.platforms}
            />
          ) : null}
          {view === "compare" ? (
            <ComparePanel
              compareQ={compareQ}
              setCompareQ={setCompareQ}
              compare={compare}
              compareLoading={compareLoading}
              onSearch={() => {
                setCompareLoading(true);
                api
                  .compare(compareQ)
                  .then(setCompare)
                  .catch(() => setCompare(null))
                  .finally(() => setCompareLoading(false));
              }}
              crossPrice={staticData.crossPrice}
              onPickGame={openGameDetail}
            />
          ) : null}
          {view === "rankings" ? (
            <RankingsPanel
              rankings={rankings}
              rankingAt={rankingAt}
              rankPlatform={rankPlatform}
              setRankPlatform={setRankPlatform}
              rankCat={rankCat}
              setRankCat={setRankCat}
              loading={rankLoading}
              onSelectRanking={findGameByRanking}
              onRefresh={triggerCrawl}
              crawlBusy={crawlBusy || crawlStatus?.busy}
            />
          ) : null}
          {view === "catalog" ? (
            <CatalogPanel
              games={games}
              selectedId={selectedId}
              loading={listLoading}
              onSelect={(g) => {
                openGameDetail(g);
                setSelectedId(g.id);
              }}
            />
          ) : null}
          {view === "combos" ? (
            <ComboLabPanel key={comboSeedKey} seedTags={comboSeedTags} />
          ) : null}
          {view === "data" ? <DataAdminPanel /> : null}
          </Suspense>
        </div>
      </div>

      <DetailDrawer
        open={!!detail}
        title={detail?.title ?? "详情"}
        onClose={() => setDetail(null)}
      >
        {detail ? (
          <div className="detail-body">
            <div className="meta">
              <PlatformBadge platform={detail.platform} />
              <span>{formatPrice(detail.price, detail.is_free)}</span>
              {detail.score != null ? <span>★ {detail.score}</span> : null}
              {detail.discount_pct ? <span>折扣 {detail.discount_pct}%</span> : null}
            </div>
            {detail.player_count != null ? (
              <p>当前在线：{detail.player_count.toLocaleString()}</p>
            ) : null}
            {detail.review_label ? <p className="muted">评价：{detail.review_label}</p> : null}
            <div className="drawer-actions">
              {detail.id > 0 ? (
                <button type="button" className="btn" onClick={() => goHistoryFor(detail.id)}>
                  查看历史曲线
                </button>
              ) : (
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    setCompareQ(detail.title);
                    setView("compare");
                    setDetail(null);
                    setCompareLoading(true);
                    api
                      .compare(detail.title)
                      .then(setCompare)
                      .catch(() => setCompare(null))
                      .finally(() => setCompareLoading(false));
                  }}
                >
                  去比价
                </button>
              )}
              {detail.store_url ? (
                <a className="btn ghost" href={detail.store_url} target="_blank" rel="noreferrer">
                  打开商店页 ↗
                </a>
              ) : null}
            </div>
            <p className="muted small">
              平台 {PLATFORM_NAMES[detail.platform] ?? detail.platform}
              {history?.game?.id === detail.id && history.game.description
                ? ` · ${history.game.description}`
                : ""}
            </p>
            {shortDate(rankingAt) ? (
              <p className="muted small">排行快照参考：{shortDate(rankingAt)}</p>
            ) : null}
          </div>
        ) : null}
      </DetailDrawer>
    </div>
  );
}
