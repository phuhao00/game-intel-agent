import { useCallback, useEffect, useMemo, useState, type MouseEvent, type ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  Legend,
} from "recharts";
import {
  api,
  formatPrice,
  PLATFORM_COLORS,
  PLATFORM_NAMES,
  shortDate,
  type ComboHeatmap,
  type ComboIdea,
  type ComboItem,
  type MultiComboItem,
  type OpportunityItem,
  type TagInsight,
  type TagOverviewItem,
} from "./api";
import { DetailDrawer, EmptyState, PlatformBadge, SkeletonBlock } from "./feedback";
import {
  MultiComboBarChart,
  MultiComboBubbleChart,
  MultiComboEmpty,
  MultiComboSankeyChart,
  MultiComboStackedChart,
} from "./comboLabMultiCharts";

const TOOLTIP_STYLE = {
  background: "#0f172a",
  border: "1px solid rgba(148,163,184,0.2)",
  borderRadius: 8,
  fontSize: 12,
};
const CHART_GRID = "rgba(148,163,184,0.14)";
const CHART_AXIS = "#94a3b8";

const RARITY_CLASS: Record<string, string> = {
  空白: "rarity-blank",
  稀有: "rarity-rare",
  少见: "rarity-uncommon",
  常见: "rarity-common",
  热门: "rarity-hot",
};

/** 常见 Steam 标签中文对照（tooltip / 侧栏辅助阅读） */
const TAG_CN: Record<string, string> = {
  Action: "动作",
  Adventure: "冒险",
  Indie: "独立",
  RPG: "角色扮演",
  Simulation: "模拟",
  Strategy: "策略",
  Casual: "休闲",
  Puzzle: "解谜",
  Horror: "恐怖",
  Survival: "生存",
  "Early Access": "抢先体验",
  "Free to Play": "免费游玩",
  Multiplayer: "多人",
  Singleplayer: "单人",
  Roguelike: "肉鸽",
  "Roguelite": "肉鸽-lite",
  Platformer: "平台跳跃",
  Shooter: "射击",
  Racing: "竞速",
  Sports: "体育",
  MMO: "大型多人在线",
  Sandbox: "沙盒",
  "Open World": "开放世界",
  Metroidvania: "类银河战士恶魔城",
  "Visual Novel": "视觉小说",
};

function tagDisplay(tag: string): string {
  const cn = TAG_CN[tag];
  return cn ? `${tag}（${cn}）` : tag;
}

function comboPhrase(a: string, b: string, count: number): string {
  return `${a} + ${b} 有 ${count} 款`;
}

type HotPair = { a: string; b: string; count: number };

function topHotPairs(heatmap: ComboHeatmap, limit = 5): HotPair[] {
  const pairs: HotPair[] = [];
  const n = heatmap.labels.length;
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      const count = heatmap.matrix[i]?.[j] ?? 0;
      if (count > 0) {
        pairs.push({ a: heatmap.labels[i], b: heatmap.labels[j], count });
      }
    }
  }
  return pairs.sort((x, y) => y.count - x.count).slice(0, limit);
}

function heatCellColor(val: number, max: number, isDiagonal: boolean): string {
  if (val <= 0) return "rgba(10, 14, 20, 0.85)";
  const t = Math.min(1, val / max);
  if (isDiagonal) {
    const a = 0.18 + t * 0.72;
    return `rgba(251, 191, 36, ${a})`;
  }
  const r = Math.round(8 + (1 - t) * 12);
  const g = Math.round(28 + t * 184);
  const b = Math.round(36 + t * 155);
  const a = 0.35 + t * 0.65;
  return `rgba(${r}, ${g}, ${b}, ${a})`;
}

type TabId = "insight" | "combos" | "opportunities" | "ideas";
type ComboSizeTab = 2 | 3 | 4;

function comboSampleLabel(combo: ComboItem | MultiComboItem): string {
  const reps = combo.games?.slice(0, 2).map((g) => g.title).filter(Boolean);
  const repTxt = reps?.length ? ` · 代表：${reps.join("、")}` : "";
  const band = "price_band" in combo && combo.price_band ? ` · ${combo.price_band}` : "";
  const warn = combo.insufficient ? " · 样本偏少" : "";
  return `${combo.count} 款 · 均分 ${combo.avg_score ?? "—"}${band}${repTxt}${warn}`;
}

export function ComboLabPanel({ seedTags }: { seedTags?: string[] } = {}) {
  const [tab, setTab] = useState<TabId>("combos");
  const [comboSizeTab, setComboSizeTab] = useState<ComboSizeTab>(2);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [tagItems, setTagItems] = useState<TagOverviewItem[]>([]);
  const [tagSearch, setTagSearch] = useState("");
  const [selectedTags, setSelectedTags] = useState<string[]>(() => {
    if (seedTags?.length) return seedTags.slice(0, 6);
    try {
      const raw = new URLSearchParams(window.location.search).get("tags");
      if (!raw) return [];
      return raw
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean)
        .slice(0, 8);
    } catch {
      return [];
    }
  });

  const [combos, setCombos] = useState<ComboItem[]>([]);
  const [multiCombos, setMultiCombos] = useState<MultiComboItem[]>([]);
  const [multiHot, setMultiHot] = useState<MultiComboItem[]>([]);
  const [multiScarce, setMultiScarce] = useState<MultiComboItem[]>([]);
  const [multiMeta, setMultiMeta] = useState<{
    sample_n?: number;
    confidence?: string;
    insufficient?: boolean;
    size?: number;
  }>({});
  const [heatmap, setHeatmap] = useState<ComboHeatmap | null>(null);
  const [comboMeta, setComboMeta] = useState<{
    sample_n?: number;
    source?: string;
    insufficient?: boolean;
  }>({});
  const [oppMeta, setOppMeta] = useState<{
    insufficient?: boolean;
    confidence?: string;
    sample_n?: number;
  }>({});
  const [minCount, setMinCount] = useState(1);
  const [opps, setOpps] = useState<OpportunityItem[]>([]);
  const [ideas, setIdeas] = useState<ComboIdea[]>([]);
  const [tagEmptyMsg, setTagEmptyMsg] = useState<string | null>(null);

  const [insight, setInsight] = useState<TagInsight | null>(null);
  const [insightLoading, setInsightLoading] = useState(false);
  const [queryResult, setQueryResult] = useState<ComboItem | null>(null);
  const [queryLoading, setQueryLoading] = useState(false);

  const [drawer, setDrawer] = useState<{
    title: string;
    body: ReactNode;
  } | null>(null);

  const [saveMsg, setSaveMsg] = useState<string | null>(null);
  const [customTitle, setCustomTitle] = useState("");
  const [customReason, setCustomReason] = useState("");
  const [multiHighlight, setMultiHighlight] = useState<string | null>(null);

  const openMultiCombo = useCallback((c: MultiComboItem) => {
    setMultiHighlight(c.label);
    setSelectedTags(c.tags);
    setDrawer({
      title: c.label,
      body: (
        <ComboDetail
          combo={c}
          rationale={c.rationale}
          confidence={c.confidence}
          priceBand={c.price_band}
        />
      ),
    });
  }, []);

  const loadMulti = useCallback(async (size: 3 | 4) => {
    try {
      const res = await api.multiCombos({ size, min_count: 1, limit: 30 });
      setMultiCombos(res.combos);
      setMultiHot(res.top_hot ?? res.combos.slice(0, 10));
      setMultiScarce(res.top_scarce ?? []);
      setMultiMeta({
        sample_n: res.meta?.sample_n ?? res.game_universe,
        confidence: res.confidence,
        insufficient: res.insufficient,
        size: res.size,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  const loadCore = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, comboRes, oppRes, ideaRes] = await Promise.all([
        api.tagsOverview(),
        api.combos({ min_count: minCount, limit: 36 }),
        api.comboOpportunities({ limit: 16 }),
        api.comboIdeas(),
      ]);
      setTagItems(ov.items);
      setTagEmptyMsg(ov.empty ? ov.message ?? "暂无真实标签，请先爬取" : null);
      setCombos(comboRes.combos);
      setHeatmap(comboRes.heatmap ?? null);
      setComboMeta({
        sample_n: comboRes.meta?.sample_n ?? comboRes.game_universe,
        source: comboRes.meta?.source,
        insufficient: comboRes.insufficient,
      });
      setOpps(oppRes.opportunities);
      setOppMeta({
        insufficient: oppRes.insufficient,
        confidence: oppRes.confidence,
        sample_n: oppRes.meta?.sample_n,
      });
      setIdeas(ideaRes.ideas);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [minCount]);

  useEffect(() => {
    void loadCore();
  }, [loadCore]);

  useEffect(() => {
    if (comboSizeTab === 3 || comboSizeTab === 4) {
      setMultiHighlight(null);
      void loadMulti(comboSizeTab);
    }
  }, [comboSizeTab, loadMulti]);

  const filteredTags = useMemo(() => {
    const q = tagSearch.trim().toLowerCase();
    if (!q) return tagItems.slice(0, 48);
    return tagItems.filter((t) => t.tag.toLowerCase().includes(q)).slice(0, 48);
  }, [tagItems, tagSearch]);

  const toggleTag = (tag: string) => {
    setSelectedTags((prev) =>
      prev.includes(tag) ? prev.filter((t) => t !== tag) : [...prev, tag].slice(0, 8),
    );
  };

  const loadInsight = async (tag: string) => {
    setTab("insight");
    setInsightLoading(true);
    try {
      const data = await api.tagInsight(tag);
      setInsight(data);
      setSelectedTags((prev) => (prev.includes(data.tag) ? prev : [...prev, data.tag].slice(0, 8)));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setInsightLoading(false);
    }
  };

  const runQuery = async (tags?: string[]) => {
    const list = tags ?? selectedTags;
    if (list.length < 2) {
      setSaveMsg("请至少选择 2 个标签再查询组合");
      return;
    }
    setTab("combos");
    setQueryLoading(true);
    setSaveMsg(null);
    try {
      const data =
        list.length >= 3
          ? await api.multiComboQuery(list)
          : await api.comboQuery(list);
      const multiExtra =
        list.length >= 3
          ? (data as unknown as MultiComboItem & { message?: string })
          : null;
      setQueryResult(data as ComboItem & { message?: string; exists?: boolean });
      setDrawer({
        title: data.label || list.join(" + "),
        body: (
          <ComboDetail
            combo={data as ComboItem}
            message={(data as { message?: string }).message}
            rationale={multiExtra?.rationale}
            confidence={multiExtra?.confidence}
            priceBand={multiExtra?.price_band}
          />
        ),
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setQueryLoading(false);
    }
  };

  const saveIdea = async (tags: string[], title?: string, rationale?: string, score?: number | null) => {
    if (tags.length < 2) {
      setSaveMsg("保存创意至少需要 2 个标签");
      return;
    }
    try {
      await api.createComboIdea({
        title: title || customTitle || tags.join(" + "),
        tags,
        rationale: rationale || customReason || undefined,
        source: "user",
        score_hint: score ?? undefined,
      });
      setSaveMsg("已保存到组合创意");
      setCustomTitle("");
      setCustomReason("");
      const ideaRes = await api.comboIdeas();
      setIdeas(ideaRes.ideas);
      setTab("ideas");
    } catch (e) {
      setSaveMsg(e instanceof Error ? e.message : String(e));
    }
  };

  const deleteIdea = async (id: number) => {
    await api.deleteComboIdea(id);
    setIdeas((prev) => prev.filter((i) => i.id !== id));
  };

  const heatMax = Math.max(
    ...combos.map((c) => c.count),
    ...multiCombos.map((c) => c.count),
    1,
  );
  const activeMultiList = multiCombos;

  if (loading) {
    return (
      <div className="panel">
        <SkeletonBlock rows={10} tall />
      </div>
    );
  }

  if (error) {
    return (
      <div className="panel">
        <EmptyState
          title="类型实验室加载失败"
          hint={error}
          action={
            <button type="button" className="btn" onClick={() => void loadCore()}>
              重试
            </button>
          }
        />
      </div>
    );
  }

  return (
    <div className="view-stack combo-lab">
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>类型实验室</h2>
            <p className="hint">
              仅库内真实标签共现 · 样本不足时显示「样本不足」而非编造趋势
              {comboMeta.sample_n != null ? ` · n=${comboMeta.sample_n}` : ""}
            </p>
          </div>
          <div className="seg" role="tablist">
            {(
              [
                ["combos", "组合排行"],
                ["insight", "单点洞察"],
                ["opportunities", "创新机会"],
                ["ideas", "我的创意"],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={`seg-btn${tab === id ? " on" : ""}`}
                onClick={() => setTab(id)}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="combo-picker">
          <div className="toolbar">
            <input
              value={tagSearch}
              onChange={(e) => setTagSearch(e.target.value)}
              placeholder="搜索标签：Roguelike / MMO / RPG / 二次元…"
              aria-label="搜索标签"
              style={{ flex: 1, minWidth: 180 }}
            />
            <button
              type="button"
              className="btn"
              disabled={selectedTags.length < 2 || queryLoading}
              onClick={() => void runQuery()}
            >
              {queryLoading ? "查询中…" : "查询组合"}
            </button>
            <button
              type="button"
              className="btn ghost"
              disabled={selectedTags.length < 2}
              onClick={() => void saveIdea(selectedTags)}
            >
              保存创意
            </button>
            {selectedTags.length ? (
              <button type="button" className="btn ghost" onClick={() => setSelectedTags([])}>
                清空选择
              </button>
            ) : null}
          </div>
          {selectedTags.length ? (
            <div className="chip-row">
              {selectedTags.map((t) => (
                <button key={t} type="button" className="chip on" onClick={() => toggleTag(t)}>
                  {t} ×
                </button>
              ))}
            </div>
          ) : (
            <p className="muted small">多选 2+ 标签以查询组合现状或保存创意（3 个以上走多元组合查询）</p>
          )}
          <div className="chip-row wrap">
            {filteredTags.length === 0 ? (
              <EmptyState
                title={tagEmptyMsg ? "暂无真实标签" : "无匹配标签"}
                hint={tagEmptyMsg ?? "换个关键词，或侧栏「立即更新」爬取 Steam tags / Epic categories / TapTap 标签"}
              />
            ) : (
              filteredTags.map((t) => (
                <button
                  key={`${t.tag}-${t.tag_type ?? ""}`}
                  type="button"
                  className={`chip${selectedTags.includes(t.tag) ? " on" : ""}`}
                  onClick={() => toggleTag(t.tag)}
                  onDoubleClick={() => void loadInsight(t.tag)}
                  title="单击多选 · 双击查看单点洞察"
                >
                  {t.tag}
                  <strong>{t.count}</strong>
                </button>
              ))
            )}
          </div>
          {saveMsg ? <p className="crawl-msg">{saveMsg}</p> : null}
        </div>
      </section>

      {tab === "insight" ? (
        <InsightSection
          insight={insight}
          loading={insightLoading}
          onPickPartner={(t) => {
            toggleTag(t);
          }}
          onOpenInsight={(t) => void loadInsight(t)}
        />
      ) : null}

      {tab === "combos" ? (
        <>
          <section className="panel combo-size-tabs">
            <div className="panel-head">
              <div>
                <h2>多元组合（3+ 标签）</h2>
                <p className="hint">
                  2 标签为两两共现；3/4 标签为多元玩法组合排行
                  {multiMeta.sample_n != null && comboSizeTab >= 3
                    ? ` · n=${multiMeta.sample_n}`
                    : ""}
                  {multiMeta.confidence && comboSizeTab >= 3
                    ? ` · 置信：${multiMeta.confidence}`
                    : ""}
                </p>
              </div>
              <div className="seg" role="tablist" aria-label="组合大小">
                {([2, 3, 4] as const).map((n) => (
                  <button
                    key={n}
                    type="button"
                    className={`seg-btn${comboSizeTab === n ? " on" : ""}`}
                    onClick={() => setComboSizeTab(n)}
                  >
                    {n === 2 ? "2 标签" : `${n} 标签`}
                  </button>
                ))}
              </div>
            </div>
          </section>

          {comboSizeTab === 2 ? (
            <div className="grid">
              <article className="panel">
                <div className="panel-head">
                  <div>
                    <h2>共现组合 Top</h2>
                    <p className="hint">基于库内真实标签两两共现 · 频次越高越「常见」</p>
                  </div>
                  <div className="toolbar">
                    <label className="muted small">
                      最少共现{" "}
                      <select
                        value={minCount}
                        onChange={(e) => setMinCount(Number(e.target.value))}
                      >
                        {[1, 2, 3].map((n) => (
                          <option key={n} value={n}>
                            {n}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                </div>
                {queryResult ? (
                  <div className="query-banner">
                    <strong>查询：{queryResult.label}</strong>
                    <span className={`rarity-pill ${RARITY_CLASS[queryResult.rarity] ?? ""}`}>
                      {queryResult.rarity}
                    </span>
                    <span>{queryResult.count} 款</span>
                    <span>均分 {queryResult.avg_score ?? "—"}</span>
                  </div>
                ) : null}
                {combos.length === 0 ? (
                  <EmptyState
                    title={comboMeta.insufficient ? "样本不足" : "暂无共现组合"}
                    hint="请先爬取带标签的真实游戏；默认不会注入演示假游戏"
                  />
                ) : (
                  <ul className="combo-list stagger">
                    {combos.map((c) => (
                      <li key={c.label} className="combo-row">
                        <button
                          type="button"
                          className="combo-main"
                          onClick={() => {
                            setSelectedTags(c.tags);
                            setDrawer({
                              title: c.label,
                              body: <ComboDetail combo={c} />,
                            });
                          }}
                        >
                          <div className="combo-title">
                            <strong>{c.label}</strong>
                            <span className={`rarity-pill ${RARITY_CLASS[c.rarity] ?? ""}`}>
                              {c.rarity}
                            </span>
                          </div>
                          <div className="bar">
                            <span style={{ width: `${Math.round((c.count / heatMax) * 100)}%` }} />
                          </div>
                          <div className="meta muted small">
                            <span>{comboSampleLabel(c)}</span>
                          </div>
                        </button>
                        <button
                          type="button"
                          className="btn ghost sm"
                          onClick={() =>
                            void saveIdea(c.tags, c.label, `共现 ${c.count} 款，${c.rarity}`)
                          }
                        >
                          收藏
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </article>

              <article className="panel">
                <h2>组合热力（Top 12）</h2>
                <p className="hint">
                  横轴为共现游戏数
                  {comboMeta.source ? ` · ${comboMeta.source}` : ""}
                </p>
                {combos.length === 0 ? (
                  <EmptyState title="样本不足" />
                ) : (
                  <div className="chart-box h-360">
                    <ResponsiveContainer>
                      <BarChart
                        data={combos.slice(0, 12).map((c) => ({
                          name: c.label.length > 18 ? `${c.label.slice(0, 16)}…` : c.label,
                          count: c.count,
                          full: c.label,
                        }))}
                        layout="vertical"
                        margin={{ left: 8, right: 16 }}
                      >
                        <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
                        <XAxis type="number" stroke={CHART_AXIS} allowDecimals={false} />
                        <YAxis
                          type="category"
                          dataKey="name"
                          width={120}
                          stroke={CHART_AXIS}
                          tick={{ fontSize: 11 }}
                        />
                        <Tooltip
                          contentStyle={TOOLTIP_STYLE}
                          formatter={(v: number) => [`${v} 款（n）`, "共现"]}
                        />
                        <Bar dataKey="count" name="共现数" radius={[0, 6, 6, 0]}>
                          {combos.slice(0, 12).map((c, i) => (
                            <Cell
                              key={c.label}
                              fill={i < 3 ? "#2dd4bf" : i < 7 ? "#38bdf8" : "#64748b"}
                            />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </article>
            </div>
          ) : (
            <article className="panel heatmap-panel">
              <div className="panel-head">
                <div>
                  <h2>{comboSizeTab} 标签组合排行</h2>
                  <p className="hint">
                    库内真实 {comboSizeTab} 元共现 · 样本 &lt;3 标注「样本偏少」
                  </p>
                </div>
              </div>
              {queryResult && selectedTags.length >= 3 ? (
                <div className="query-banner">
                  <strong>查询：{queryResult.label}</strong>
                  <span className={`rarity-pill ${RARITY_CLASS[queryResult.rarity] ?? ""}`}>
                    {queryResult.rarity}
                  </span>
                  <span>{queryResult.count} 款</span>
                  <span>均分 {queryResult.avg_score ?? "—"}</span>
                </div>
              ) : null}
              <div className="heatmap-layout">
                <aside className="focus-sidebar" aria-label="你该关注">
                  <h3 className="focus-title">你该关注</h3>
                  <FocusList
                    title={`Top 10 热门 ${comboSizeTab} 标签组合`}
                    hint="共现数最高，市场已验证 · 点击高亮图表"
                    highlightKey={multiHighlight}
                    items={multiHot.slice(0, 10).map((c, i) => ({
                      key: c.label,
                      rank: i + 1,
                      label: `${c.label} · ${comboSampleLabel(c)}`,
                      tags: c.tags,
                      badge: `${c.count} 款`,
                      tone: "hot" as const,
                    }))}
                    onPick={(tags, key) => {
                      setMultiHighlight(key ?? null);
                      setSelectedTags(tags);
                      void runQuery(tags);
                    }}
                  />
                  <FocusList
                    title={`Top 10 稀缺机会（${comboSizeTab} 标签）`}
                    hint="单标签热、多元共现低"
                    highlightKey={multiHighlight}
                    items={multiScarce.slice(0, 10).map((c, i) => ({
                      key: c.label,
                      rank: i + 1,
                      label: c.label,
                      sub: c.rationale,
                      tags: c.tags,
                      badge:
                        c.potential_score != null
                          ? `潜力 ${c.potential_score}`
                          : `${c.count} 款`,
                      tone: "opp" as const,
                    }))}
                    onPick={(tags, key) => {
                      setMultiHighlight(key ?? null);
                      setSelectedTags(tags);
                      void runQuery(tags);
                    }}
                  />
                </aside>
                <div className="heatmap-main multi-charts-main">
                  {activeMultiList.length === 0 ? (
                    <MultiComboEmpty
                      size={comboSizeTab}
                      sampleN={multiMeta.sample_n}
                      insufficient={multiMeta.insufficient}
                    />
                  ) : (
                    <>
                      {multiMeta.insufficient ? (
                        <p className="insufficient-banner">
                          当前库样本偏少（n={multiMeta.sample_n ?? "—"}），图表仅供参考 ·
                          建议侧栏「立即更新」扩充数据
                        </p>
                      ) : null}
                      <div className="multi-charts-grid">
                        <MultiComboBarChart
                          combos={activeMultiList}
                          limit={comboSizeTab === 3 ? 15 : 10}
                          highlightLabel={multiHighlight}
                          onPick={openMultiCombo}
                        />
                        {comboSizeTab === 3 ? (
                          <>
                            <MultiComboBubbleChart
                              combos={activeMultiList}
                              highlightLabel={multiHighlight}
                              onPick={openMultiCombo}
                            />
                            <MultiComboSankeyChart combos={activeMultiList} />
                          </>
                        ) : (
                          <MultiComboStackedChart
                            combos={activeMultiList}
                            onPick={openMultiCombo}
                          />
                        )}
                      </div>
                      <details className="multi-list-details">
                        <summary>完整排行列表（{activeMultiList.length} 条）</summary>
                        <ul className="combo-list stagger multi-combo-list">
                          {activeMultiList.map((c) => (
                            <li
                              key={c.label}
                              className={`combo-row multi-combo-card${multiHighlight === c.label ? " highlighted" : ""}`}
                            >
                              <button
                                type="button"
                                className="combo-main"
                                onClick={() => openMultiCombo(c)}
                              >
                                <div className="combo-title">
                                  <strong>{c.label}</strong>
                                  <span className={`rarity-pill ${RARITY_CLASS[c.rarity] ?? ""}`}>
                                    {c.rarity}
                                  </span>
                                  {c.insufficient ? (
                                    <span className="warn-text small">样本偏少</span>
                                  ) : null}
                                </div>
                                <div className="bar">
                                  <span
                                    style={{
                                      width: `${Math.round((c.count / heatMax) * 100)}%`,
                                    }}
                                  />
                                </div>
                                <div className="meta muted small">{comboSampleLabel(c)}</div>
                                {c.rationale ? (
                                  <p className="opp-reason small">{c.rationale}</p>
                                ) : null}
                              </button>
                              <button
                                type="button"
                                className="btn ghost sm"
                                onClick={() =>
                                  void saveIdea(
                                    c.tags,
                                    c.label,
                                    c.rationale ?? `共现 ${c.count} 款，${c.rarity}`,
                                  )
                                }
                              >
                                收藏
                              </button>
                            </li>
                          ))}
                        </ul>
                      </details>
                    </>
                  )}
                </div>
              </div>
            </article>
          )}
        </>
      ) : null}

      {tab === "combos" && comboSizeTab === 2 && heatmap && heatmap.labels.length >= 2 ? (
        <article className="panel heatmap-panel">
          <div className="panel-head">
            <div>
              <h2>共现热力矩阵</h2>
              <p className="hint">
                Top 标签两两共现 · 对角线=单标签热度 · 点击单元格查询组合 · 高亮行列辅助对照
              </p>
            </div>
          </div>
          <div className="heatmap-layout">
            <aside className="focus-sidebar" aria-label="你该关注">
              <h3 className="focus-title">你该关注</h3>
              <FocusList
                title="Top 5 热门组合"
                hint="共现数最高，市场已验证"
                items={topHotPairs(heatmap, 5).map((p, i) => ({
                  key: `${p.a}-${p.b}`,
                  rank: i + 1,
                  label: comboPhrase(p.a, p.b, p.count),
                  tags: [p.a, p.b],
                  badge: `${p.count} 款`,
                  tone: "hot",
                }))}
                onPick={(tags) => {
                  setSelectedTags(tags);
                  void runQuery(tags);
                }}
              />
              <FocusList
                title="Top 5 空白机会"
                hint="单标签热、两两共现低"
                items={opps.slice(0, 5).map((o, i) => ({
                  key: o.label,
                  rank: i + 1,
                  label: o.label,
                  sub: o.rationale,
                  tags: o.tags,
                  badge: `潜力 ${o.potential_score}`,
                  tone: "opp",
                }))}
                onPick={(tags) => {
                  setSelectedTags(tags);
                  void runQuery(tags);
                }}
              />
            </aside>
            <div className="heatmap-main">
              <HeatmapGrid
                heatmap={heatmap}
                onCell={(a, b) => {
                  if (a === b) {
                    void loadInsight(a);
                    return;
                  }
                  setSelectedTags([a, b]);
                  void runQuery([a, b]);
                }}
              />
              <div className="heatmap-legend" aria-hidden>
                <span className="legend-swatch legend-diag">对角线 · 单标签</span>
                <span className="legend-swatch legend-low">低共现</span>
                <span className="legend-swatch legend-high">高共现</span>
                <span className="legend-swatch legend-hot">高亮单元格</span>
              </div>
            </div>
          </div>
        </article>
      ) : null}

      {tab === "opportunities" ? (
        <article className="panel">
          <h2>高潜力稀缺组合</h2>
          <p className="hint">
            启发式：单标签热、两两共现低
            {oppMeta.confidence ? ` · 置信：${oppMeta.confidence}` : ""}
            {oppMeta.sample_n != null ? ` · n=${oppMeta.sample_n}` : ""}
          </p>
          {opps.length === 0 ? (
            <EmptyState
              title={oppMeta.insufficient ? "样本不足" : "暂无机会条目"}
              hint="请先爬取更多带标签游戏；不会编造空白机会"
            />
          ) : (
            <div className="stagger opp-grid">
              {opps.map((o) => (
                <div key={o.label} className="opp-card">
                  <div className="combo-title">
                    <strong>{o.label}</strong>
                    <span className={`rarity-pill ${RARITY_CLASS[o.rarity] ?? ""}`}>{o.rarity}</span>
                  </div>
                  <div className="meta muted small">
                    <span>潜力 {o.potential_score}</span>
                    <span>共现 {o.count}</span>
                    <span>
                      {o.tag_a_count} × {o.tag_b_count}
                    </span>
                  </div>
                  <p className="opp-reason">{o.rationale}</p>
                  <div className="drawer-actions">
                    <button
                      type="button"
                      className="btn"
                      onClick={() => {
                        setSelectedTags(o.tags);
                        void runQuery(o.tags);
                      }}
                    >
                      查看现状
                    </button>
                    <button
                      type="button"
                      className="btn ghost"
                      onClick={() =>
                        void saveIdea(o.tags, o.label, o.rationale, o.potential_score)
                      }
                    >
                      保存创意
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </article>
      ) : null}

      {tab === "ideas" ? (
        <article className="panel">
          <h2>已保存的组合创意</h2>
          <p className="hint">写入 SQLite <code>combo_ideas</code> 表，可在数据管理中一并查看</p>
          <div className="toolbar idea-form">
            <input
              value={customTitle}
              onChange={(e) => setCustomTitle(e.target.value)}
              placeholder="创意标题（可选）"
            />
            <input
              value={customReason}
              onChange={(e) => setCustomReason(e.target.value)}
              placeholder="一句话理由（可选）"
              style={{ flex: 1, minWidth: 160 }}
            />
            <button
              type="button"
              className="btn"
              disabled={selectedTags.length < 2}
              onClick={() => void saveIdea(selectedTags)}
            >
              用当前选择保存
            </button>
          </div>
          {ideas.length === 0 ? (
            <EmptyState title="还没有收藏" hint="从组合排行或创新机会一键保存" />
          ) : (
            <ul className="combo-list">
              {ideas.map((idea) => (
                <li key={idea.id} className="combo-row">
                  <div className="combo-main static">
                    <div className="combo-title">
                      <strong>{idea.title}</strong>
                      <span className="muted small">{idea.source}</span>
                    </div>
                    <div className="chip-row">
                      {idea.tags.map((t) => (
                        <span key={t} className="chip on sm">
                          {t}
                        </span>
                      ))}
                    </div>
                    {idea.rationale ? <p className="muted small">{idea.rationale}</p> : null}
                    <div className="muted small">{shortDate(idea.created_at)}</div>
                  </div>
                  <div className="drawer-actions col">
                    <button
                      type="button"
                      className="btn ghost sm"
                      onClick={() => {
                        setSelectedTags(idea.tags);
                        void runQuery(idea.tags);
                      }}
                    >
                      查询
                    </button>
                    <button
                      type="button"
                      className="btn ghost sm danger-text"
                      onClick={() => void deleteIdea(idea.id)}
                    >
                      删除
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </article>
      ) : null}

      <DetailDrawer
        open={!!drawer}
        title={drawer?.title ?? ""}
        onClose={() => setDrawer(null)}
      >
        {drawer?.body}
      </DetailDrawer>
    </div>
  );
}

function FocusList({
  title,
  hint,
  items,
  highlightKey,
  onPick,
}: {
  title: string;
  hint: string;
  highlightKey?: string | null;
  items: {
    key: string;
    rank: number;
    label: string;
    sub?: string;
    tags: string[];
    badge: string;
    tone: "hot" | "opp";
  }[];
  onPick: (tags: string[], key?: string) => void;
}) {
  return (
    <section className="focus-block">
      <h4 className="focus-block-title">{title}</h4>
      <p className="focus-block-hint">{hint}</p>
      {items.length === 0 ? (
        <p className="muted small">暂无数据</p>
      ) : (
        <ol className="focus-list">
          {items.map((item) => (
            <li key={item.key}>
              <button
                type="button"
                className={`focus-item focus-${item.tone}${highlightKey === item.key ? " focus-highlight" : ""}`}
                onClick={() => onPick(item.tags, item.key)}
                title={`点击查询：${item.tags.join(" + ")}`}
              >
                <span className="focus-rank">{item.rank}</span>
                <span className="focus-body">
                  <span className="focus-label">{item.label}</span>
                  {item.sub ? <span className="focus-sub">{item.sub}</span> : null}
                </span>
                <span className="focus-badge">{item.badge}</span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function HeatmapGrid({
  heatmap,
  onCell,
}: {
  heatmap: ComboHeatmap;
  onCell: (a: string, b: string) => void;
}) {
  const max = Math.max(heatmap.max ?? 0, ...heatmap.cells.map((c) => c.count), 1);
  const n = heatmap.labels.length;
  const rowLabelWidth = Math.min(
    168,
    Math.max(96, ...heatmap.labels.map((lab) => lab.length * 7 + 16)),
  );
  const highThreshold = max * 0.55;
  const [highlight, setHighlight] = useState<{ row: number; col: number } | null>(null);
  const [tooltip, setTooltip] = useState<{
    x: number;
    y: number;
    rowLab: string;
    colLab: string;
    val: number;
    isDiagonal: boolean;
  } | null>(null);

  const showTooltip = (
    e: MouseEvent<HTMLButtonElement>,
    rowLab: string,
    colLab: string,
    val: number,
    isDiagonal: boolean,
  ) => {
    const rect = e.currentTarget.getBoundingClientRect();
    setTooltip({
      x: rect.left + rect.width / 2,
      y: rect.top - 8,
      rowLab,
      colLab,
      val,
      isDiagonal,
    });
  };

  return (
    <div className="heatmap-wrap">
      {tooltip ? (
        <div
          className="heatmap-tooltip"
          style={{ left: tooltip.x, top: tooltip.y }}
          role="tooltip"
        >
          {tooltip.isDiagonal ? (
            <>
              <strong>{tagDisplay(tooltip.rowLab)}</strong>
              <span>单标签热度：{tooltip.val} 款</span>
            </>
          ) : (
            <>
              <strong>
                {tooltip.rowLab} × {tooltip.colLab}
              </strong>
              <span>{tagDisplay(tooltip.rowLab)}</span>
              <span>{tagDisplay(tooltip.colLab)}</span>
              <span className="heatmap-tooltip-count">共现 {tooltip.val} 款</span>
            </>
          )}
        </div>
      ) : null}
      <div
        className="heatmap-grid"
        style={{
          gridTemplateColumns: `${rowLabelWidth}px repeat(${n}, minmax(40px, 1fr))`,
          gridTemplateRows: `72px repeat(${n}, minmax(36px, 1fr))`,
        }}
        onMouseLeave={() => setTooltip(null)}
      >
        <div className="heatmap-corner" />
        {heatmap.labels.map((lab, j) => (
          <div
            key={`col-${lab}`}
            className={`heatmap-label col${highlight?.col === j ? " highlight-col" : ""}`}
          >
            <span title={tagDisplay(lab)}>{lab}</span>
          </div>
        ))}
        {heatmap.labels.map((rowLab, i) => (
          <div key={`rowblock-${rowLab}`} className="heatmap-row-contents" style={{ display: "contents" }}>
            <div
              className={`heatmap-label row${highlight?.row === i ? " highlight-row" : ""}`}
              title={tagDisplay(rowLab)}
            >
              {rowLab}
            </div>
            {heatmap.matrix[i]?.map((val, j) => {
              const colLab = heatmap.labels[j];
              const isDiagonal = i === j;
              const isHot = val >= highThreshold && val > 0;
              const rowHi = highlight?.row === i;
              const colHi = highlight?.col === j;
              const selfHi = highlight?.row === i && highlight?.col === j;
              return (
                <button
                  key={`${rowLab}-${colLab}`}
                  type="button"
                  className={[
                    "heatmap-cell",
                    isDiagonal ? "diag" : "pair",
                    isHot ? "hot" : "",
                    rowHi ? "highlight-row" : "",
                    colHi ? "highlight-col" : "",
                    selfHi ? "selected" : "",
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  style={{
                    background: heatCellColor(val, max, isDiagonal),
                    color: val / max > 0.45 ? "#0a0e14" : "var(--text)",
                  }}
                  onMouseEnter={(e) => showTooltip(e, rowLab, colLab, val, isDiagonal)}
                  onMouseLeave={() => setTooltip(null)}
                  onClick={() => {
                    setHighlight({ row: i, col: j });
                    onCell(rowLab, colLab);
                  }}
                >
                  {val > 0 ? val : ""}
                </button>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}

function InsightSection({
  insight,
  loading,
  onPickPartner,
  onOpenInsight,
}: {
  insight: TagInsight | null;
  loading: boolean;
  onPickPartner: (t: string) => void;
  onOpenInsight: (t: string) => void;
}) {
  if (loading) {
    return (
      <div className="panel">
        <SkeletonBlock rows={8} tall />
      </div>
    );
  }
  if (!insight) {
    return (
      <div className="panel">
        <EmptyState title="选择一个标签查看洞察" hint="在上方标签芯片上双击，或先多选后切到本页" />
      </div>
    );
  }

  const heat = insight.heat_trend.map((h) => ({
    day: h.day.slice(5),
    value: h.avg_players ?? h.avg_score ?? 0,
  }));

  const scoreDist = (insight.score_distribution ?? []).map((d) => ({
    bin: d.bin ?? d.bucket ?? "?",
    count: d.count,
  }));
  const priceBands = (insight.price_bands ?? []).map((d) => ({
    bin: d.bin ?? d.bucket ?? "?",
    count: d.count,
  }));
  const platPie = insight.platforms.map((p) => ({
    name: PLATFORM_NAMES[p.platform] ?? p.platform,
    value: p.count,
    platform: p.platform,
  }));

  return (
    <div className="grid">
      <article className="panel">
        <div className="panel-head">
          <div>
            <h2>{insight.tag}</h2>
            <p className="hint">
              关联 {insight.game_count} 款 · 占比 {insight.share_pct}% ·{" "}
              <span className={`rarity-pill ${RARITY_CLASS[insight.rarity] ?? ""}`}>
                {insight.rarity}
              </span>
              {insight.insufficient ? " · 样本不足" : ""}
              {insight.meta?.sample_n != null ? ` · n=${insight.meta.sample_n}` : ""}
            </p>
          </div>
        </div>
        <section className="stats compact">
          <div className="stat">
            <div className="label">均分</div>
            <div className="value">{insight.avg_score ?? "—"}</div>
          </div>
          <div className="stat">
            <div className="label">价格区间</div>
            <div className="value sm">
              {insight.price_range.min != null
                ? `¥${insight.price_range.min}–${insight.price_range.max}`
                : "免费为主 / —"}
            </div>
          </div>
          <div className="stat">
            <div className="label">平台</div>
            <div className="value sm">
              {insight.platforms
                .map((p) => `${PLATFORM_NAMES[p.platform] ?? p.platform} ${p.count}`)
                .join(" · ") || "—"}
            </div>
          </div>
        </section>

        {platPie.length > 0 ? (
          <>
            <h3 className="subhead">平台占比</h3>
            <div className="chart-box h-180">
              <ResponsiveContainer>
                <PieChart>
                  <Pie data={platPie} dataKey="value" nameKey="name" innerRadius={36} outerRadius={64}>
                    {platPie.map((d) => (
                      <Cell key={d.platform} fill={PLATFORM_COLORS[d.platform] ?? "#38bdf8"} />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </>
        ) : null}

        {scoreDist.some((d) => d.count > 0) ? (
          <>
            <h3 className="subhead">评分分布</h3>
            <div className="chart-box h-180">
              <ResponsiveContainer>
                <BarChart data={scoreDist}>
                  <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
                  <XAxis dataKey="bin" stroke={CHART_AXIS} tick={{ fontSize: 11 }} />
                  <YAxis stroke={CHART_AXIS} allowDecimals={false} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Bar dataKey="count" name="游戏数" fill="#38bdf8" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </>
        ) : insight.insufficient ? (
          <EmptyState title="样本不足" hint="评分分布需更多有评分游戏" />
        ) : null}

        {priceBands.some((d) => d.count > 0) ? (
          <>
            <h3 className="subhead">价格带</h3>
            <div className="chart-box h-180">
              <ResponsiveContainer>
                <BarChart data={priceBands}>
                  <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
                  <XAxis dataKey="bin" stroke={CHART_AXIS} tick={{ fontSize: 10 }} />
                  <YAxis stroke={CHART_AXIS} allowDecimals={false} />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Bar dataKey="count" name="游戏数" fill="#2dd4bf" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </>
        ) : null}

        <h3 className="subhead">代表游戏</h3>
        {insight.games.length === 0 ? (
          <EmptyState title="无关联游戏" />
        ) : (
          <ul className="game-list">
            {insight.games.map((g) => (
              <li key={g.id} className="game-item">
                <div>
                  <strong>{g.title}</strong>
                  <div className="meta">
                    <PlatformBadge platform={g.platform} />
                    <span>{formatPrice(g.price, g.is_free)}</span>
                    <span>{g.score != null ? `★ ${g.score}` : "—"}</span>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </article>

      <article className="panel">
        <h2>热度趋势</h2>
        <p className="hint">
          有在线时序用玩家均值，否则用评分时序
          {insight.meta?.source ? ` · ${insight.meta.source}` : ""}
        </p>
        {heat.length === 0 ? (
          <EmptyState title="样本不足" hint="爬取更多 player_stats / ratings 后会出现" />
        ) : (
          <div className="chart-box h-220">
            <ResponsiveContainer>
              <BarChart data={heat}>
                <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
                <XAxis dataKey="day" stroke={CHART_AXIS} tick={{ fontSize: 11 }} />
                <YAxis stroke={CHART_AXIS} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Bar dataKey="value" name="热度" fill="#2dd4bf" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}

        <h3 className="subhead">近期资讯</h3>
        {insight.recent_news.length === 0 ? (
          <p className="muted">暂无相关资讯</p>
        ) : (
          <ul className="news-mini">
            {insight.recent_news.slice(0, 6).map((n) => (
              <li key={n.id}>
                <PlatformBadge platform={n.platform} />
                <span>{n.title}</span>
              </li>
            ))}
          </ul>
        )}

        <h3 className="subhead">常共现伙伴</h3>
        <div className="chip-row wrap">
          {insight.top_partners.map((p) => (
            <button
              key={p.tag}
              type="button"
              className="chip"
              onClick={() => onPickPartner(p.tag)}
              onDoubleClick={() => onOpenInsight(p.tag)}
            >
              {p.tag}
              <strong>{p.count}</strong>
            </button>
          ))}
        </div>
      </article>
    </div>
  );
}

function ComboDetail({
  combo,
  message,
  rationale,
  confidence,
  priceBand,
}: {
  combo: ComboItem;
  message?: string;
  rationale?: string;
  confidence?: string;
  priceBand?: string | null;
}) {
  const scoreDist = (combo.score_distribution ?? []).map((d) => ({
    bin: d.bin ?? d.bucket ?? "?",
    count: d.count,
  }));
  const platPie = combo.platforms.map((p) => ({
    name: PLATFORM_NAMES[p.platform] ?? p.platform,
    value: p.count,
    platform: p.platform,
  }));

  return (
    <div className="detail-body">
      <div className="meta">
        <span className={`rarity-pill ${RARITY_CLASS[combo.rarity] ?? ""}`}>{combo.rarity}</span>
        <span>{combo.count} 款游戏</span>
        <span>均分 {combo.avg_score ?? "—"}</span>
        <span>占比 {combo.share_pct}%</span>
        {priceBand ? <span>主价格带 {priceBand}</span> : null}
        {confidence ? <span>置信 {confidence}</span> : null}
        {combo.insufficient ? <span className="warn-text">样本偏少</span> : null}
      </div>
      {message ? <p>{message}</p> : null}
      {rationale ? <p className="opp-reason">{rationale}</p> : null}
      {combo.meta?.source ? (
        <p className="muted small">
          来源：{combo.meta.source}
          {combo.meta.sample_n != null ? ` · n=${combo.meta.sample_n}` : ""}
        </p>
      ) : null}

      {platPie.length > 0 ? (
        <div className="chart-box h-160">
          <ResponsiveContainer>
            <PieChart>
              <Pie data={platPie} dataKey="value" nameKey="name" innerRadius={28} outerRadius={52}>
                {platPie.map((d) => (
                  <Cell key={d.platform} fill={PLATFORM_COLORS[d.platform] ?? "#38bdf8"} />
                ))}
              </Pie>
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
        </div>
      ) : null}

      {scoreDist.some((d) => d.count > 0) ? (
        <div className="chart-box h-160">
          <ResponsiveContainer>
            <BarChart data={scoreDist}>
              <XAxis dataKey="bin" stroke={CHART_AXIS} tick={{ fontSize: 10 }} />
              <YAxis stroke={CHART_AXIS} allowDecimals={false} width={28} />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Bar dataKey="count" fill="#38bdf8" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      ) : null}

      <h3 className="subhead">代表游戏</h3>
      {combo.games.length === 0 ? (
        <EmptyState title="尚无现成游戏" hint="这可能是创新空白 — 适合作为新组合方向" />
      ) : (
        <ul className="game-list">
          {combo.games.map((g) => (
            <li key={g.id} className="game-item">
              <div>
                <strong>{g.title}</strong>
                <div className="meta">
                  <PlatformBadge platform={g.platform} />
                  <span>{formatPrice(g.price, g.is_free)}</span>
                  <span>{g.score != null ? `★ ${g.score}` : "—"}</span>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
