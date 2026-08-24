import { useMemo } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Sankey,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import type { MultiComboItem } from "./api";
import { EmptyState } from "./feedback";

const TOOLTIP_STYLE = {
  background: "#0f172a",
  border: "1px solid rgba(148,163,184,0.2)",
  borderRadius: 8,
  fontSize: 12,
};
const CHART_GRID = "rgba(148,163,184,0.14)";
const CHART_AXIS = "#94a3b8";

const RARITY_FILL: Record<string, string> = {
  空白: "#a78bfa",
  稀有: "#2dd4bf",
  少见: "#38bdf8",
  常见: "#64748b",
  热门: "#fbbf24",
};

function scoreFill(score: number | null, insufficient?: boolean): string {
  if (insufficient) return "rgba(100, 116, 139, 0.45)";
  if (score == null) return "#64748b";
  if (score >= 8) return "#2dd4bf";
  if (score >= 6) return "#38bdf8";
  if (score >= 4) return "#fbbf24";
  return "#f87171";
}

function rarityFill(rarity: string, insufficient?: boolean): string {
  if (insufficient) return "rgba(100, 116, 139, 0.45)";
  return RARITY_FILL[rarity] ?? "#38bdf8";
}

function shortLabel(label: string, max = 22): string {
  return label.length > max ? `${label.slice(0, max - 1)}…` : label;
}

export type MultiChartRow = {
  label: string;
  shortName: string;
  count: number;
  avgScore: number | null;
  rarity: string;
  insufficient: boolean;
  tags: string[];
  combo: MultiComboItem;
};

function toChartRows(combos: MultiComboItem[]): MultiChartRow[] {
  return combos.map((c) => ({
    label: c.label,
    shortName: shortLabel(c.label),
    count: c.count,
    avgScore: c.avg_score,
    rarity: c.rarity,
    insufficient: !!c.insufficient,
    tags: c.tags,
    combo: c,
  }));
}

type SankeyData = {
  nodes: { name: string }[];
  links: { source: number; target: number; value: number }[];
};

/** 从 Top 组合聚合 TagA→TagB→TagC 流向（桑基图） */
export function buildSankeyFromCombos(combos: MultiComboItem[], limit = 20): SankeyData {
  const nodeIndex = new Map<string, number>();
  const nodes: { name: string }[] = [];
  const linkMap = new Map<string, number>();

  const nodeKey = (depth: number, tag: string) => `${depth}:${tag}`;

  const ensureNode = (depth: number, tag: string): number => {
    const key = nodeKey(depth, tag);
    let idx = nodeIndex.get(key);
    if (idx == null) {
      idx = nodes.length;
      nodeIndex.set(key, idx);
      nodes.push({ name: depth === 0 ? tag : `  ${tag}` });
    }
    return idx;
  };

  for (const c of combos.slice(0, limit)) {
    if (c.tags.length < 3) continue;
    const w = c.count;
    for (let i = 0; i < c.tags.length - 1; i++) {
      const src = ensureNode(i, c.tags[i]);
      const tgt = ensureNode(i + 1, c.tags[i + 1]);
      const lk = `${src}->${tgt}`;
      linkMap.set(lk, (linkMap.get(lk) ?? 0) + w);
    }
  }

  const links = [...linkMap.entries()].map(([k, value]) => {
    const [s, t] = k.split("->");
    return { source: Number(s), target: Number(t), value };
  });

  return { nodes, links };
}

/** 4 标签堆叠条：前两标签为组，后两标签堆叠 count */
export type StackedRow = {
  group: string;
  fullGroup: string;
  [seg: string]: string | number;
};

export function buildStacked4Tag(combos: MultiComboItem[], topGroups = 8): {
  rows: StackedRow[];
  segments: string[];
} {
  const byGroup = new Map<string, Map<string, number>>();
  for (const c of combos) {
    if (c.tags.length < 4) continue;
    const group = `${c.tags[0]} + ${c.tags[1]}`;
    const tail = `${c.tags[2]} + ${c.tags[3]}`;
    if (!byGroup.has(group)) byGroup.set(group, new Map());
    const seg = byGroup.get(group)!;
    seg.set(tail, (seg.get(tail) ?? 0) + c.count);
  }

  const sortedGroups = [...byGroup.entries()]
    .map(([g, segs]) => ({
      group: g,
      total: [...segs.values()].reduce((a, b) => a + b, 0),
      segs,
    }))
    .sort((a, b) => b.total - a.total)
    .slice(0, topGroups);

  const segSet = new Set<string>();
  for (const { segs } of sortedGroups) {
    for (const s of [...segs.entries()].sort((a, b) => b[1] - a[1]).slice(0, 4).map(([k]) => k)) {
      segSet.add(s);
    }
  }
  const segments = [...segSet];

  const rows: StackedRow[] = sortedGroups.map(({ group, segs }) => {
    const row: StackedRow = { group: shortLabel(group, 28), fullGroup: group };
    for (const seg of segments) {
      row[seg] = segs.get(seg) ?? 0;
    }
    return row;
  });

  return { rows, segments };
}

const STACK_COLORS = ["#2dd4bf", "#38bdf8", "#a78bfa", "#fbbf24", "#f87171", "#64748b"];

function MultiBarTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: { payload: MultiChartRow }[];
}) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div style={{ ...TOOLTIP_STYLE, padding: "8px 12px" }}>
      <div style={{ fontWeight: 600, marginBottom: 4 }}>{row.label}</div>
      <div>游戏数：{row.count} 款</div>
      <div>均分：{row.avgScore ?? "—"}</div>
      <div>稀缺度：{row.rarity}</div>
      {row.insufficient ? <div style={{ color: "#fbbf24" }}>样本偏少（&lt;3）</div> : null}
    </div>
  );
}

function BubbleTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: { payload: MultiChartRow }[];
}) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div style={{ ...TOOLTIP_STYLE, padding: "8px 12px" }}>
      <div style={{ fontWeight: 600, marginBottom: 4 }}>{row.shortName}</div>
      <div>游戏数：{row.count}</div>
      <div>均分：{row.avgScore ?? "—"}</div>
      <div>稀缺度：{row.rarity}</div>
    </div>
  );
}

export function MultiComboEmpty({
  size,
  sampleN,
  insufficient,
}: {
  size: 3 | 4;
  sampleN?: number;
  insufficient?: boolean;
}) {
  return (
    <EmptyState
      title={insufficient ? "样本不足" : `暂无足够 ${size} 标签组合数据`}
      hint={
        sampleN != null
          ? `当前库内样本 ${sampleN} 款 · 请先在侧栏「立即更新」爬取更多带玩法标签的游戏`
          : "请先在侧栏「立即更新」爬取更多带玩法标签的游戏"
      }
    />
  );
}

export function MultiComboBarChart({
  combos,
  limit,
  highlightLabel,
  colorMode = "score",
  onPick,
}: {
  combos: MultiComboItem[];
  limit: number;
  highlightLabel?: string | null;
  colorMode?: "score" | "rarity";
  onPick: (combo: MultiComboItem) => void;
}) {
  const rows = useMemo(() => toChartRows(combos.slice(0, limit)), [combos, limit]);
  if (rows.length === 0) return null;

  const height = Math.max(280, rows.length * 28 + 48);

  return (
    <div className="multi-chart-block">
      <h3 className="subhead">Top {limit} 组合 · 横向条形图</h3>
      <p className="hint chart-meta">
        横轴=游戏数 · 颜色=
        {colorMode === "score" ? "均分（绿高红低）" : "稀缺度"} · 样本&lt;3 灰显 · 点击查看详情
      </p>
      <div className="chart-box" style={{ height }}>
        <ResponsiveContainer>
          <BarChart data={rows} layout="vertical" margin={{ left: 4, right: 16, top: 4, bottom: 4 }}>
            <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" horizontal={false} />
            <XAxis type="number" stroke={CHART_AXIS} allowDecimals={false} />
            <YAxis
              type="category"
              dataKey="shortName"
              width={130}
              stroke={CHART_AXIS}
              tick={{ fontSize: 11 }}
            />
            <Tooltip content={<MultiBarTooltip />} />
            <Bar
              dataKey="count"
              name="游戏数"
              radius={[0, 6, 6, 0]}
              cursor="pointer"
              onClick={(data) => {
                const row = data as unknown as MultiChartRow;
                if (row?.combo) onPick(row.combo);
              }}
            >
              {rows.map((row) => (
                <Cell
                  key={row.label}
                  fill={
                    colorMode === "rarity"
                      ? rarityFill(row.rarity, row.insufficient)
                      : scoreFill(row.avgScore, row.insufficient)
                  }
                  stroke={highlightLabel === row.label ? "#fbbf24" : undefined}
                  strokeWidth={highlightLabel === row.label ? 2 : 0}
                  opacity={highlightLabel && highlightLabel !== row.label ? 0.45 : 1}
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function MultiComboBubbleChart({
  combos,
  highlightLabel,
  onPick,
}: {
  combos: MultiComboItem[];
  highlightLabel?: string | null;
  onPick: (combo: MultiComboItem) => void;
}) {
  const rows = useMemo(
    () =>
      toChartRows(combos.slice(0, 20)).filter(
        (r) => r.avgScore != null && r.count > 0,
      ),
    [combos],
  );
  if (rows.length < 2) return null;

  return (
    <div className="multi-chart-block">
      <h3 className="subhead">规模 × 质量 · 气泡图</h3>
      <p className="hint chart-meta">横轴=游戏数 · 纵轴=均分 · 气泡大小=样本量 · 点击查询详情</p>
      <div className="chart-box h-320">
        <ResponsiveContainer>
          <ScatterChart margin={{ top: 12, right: 16, bottom: 8, left: 8 }}>
            <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" />
            <XAxis
              type="number"
              dataKey="count"
              name="游戏数"
              stroke={CHART_AXIS}
              allowDecimals={false}
              label={{ value: "游戏数", position: "insideBottom", offset: -4, fill: CHART_AXIS, fontSize: 11 }}
            />
            <YAxis
              type="number"
              dataKey="avgScore"
              name="均分"
              stroke={CHART_AXIS}
              domain={[0, 10]}
              label={{ value: "均分", angle: -90, position: "insideLeft", fill: CHART_AXIS, fontSize: 11 }}
            />
            <ZAxis type="number" dataKey="count" range={[60, 400]} />
            <Tooltip content={<BubbleTooltip />} />
            <Scatter
              name="组合"
              data={rows}
              cursor="pointer"
              onClick={(data) => {
                const row = data as unknown as MultiChartRow;
                if (row?.combo) onPick(row.combo);
              }}
            >
              {rows.map((row) => (
                <Cell
                  key={row.label}
                  fill={scoreFill(row.avgScore, row.insufficient)}
                  stroke={highlightLabel === row.label ? "#fbbf24" : "rgba(15,23,42,0.6)"}
                  strokeWidth={highlightLabel === row.label ? 2 : 1}
                  opacity={highlightLabel && highlightLabel !== row.label ? 0.4 : 0.85}
                />
              ))}
            </Scatter>
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function MultiComboSankeyChart({ combos }: { combos: MultiComboItem[] }) {
  const data = useMemo(() => buildSankeyFromCombos(combos, 18), [combos]);
  if (data.links.length < 2 || data.nodes.length < 4) return null;

  return (
    <div className="multi-chart-block">
      <h3 className="subhead">标签流向 · 桑基图</h3>
      <p className="hint chart-meta">
        左→右为组合内标签字母序（Tag₁→Tag₂→Tag₃）· 流宽=共现频次 · Top 18 组合聚合
      </p>
      <div className="chart-box h-360">
        <ResponsiveContainer>
          <Sankey
            data={data}
            nodePadding={24}
            nodeWidth={10}
            link={{ stroke: "rgba(45,212,191,0.35)", fill: "rgba(45,212,191,0.25)" }}
            node={{ fill: "#38bdf8", stroke: "#0f172a" }}
            margin={{ top: 8, right: 80, bottom: 8, left: 8 }}
          >
            <Tooltip
              contentStyle={TOOLTIP_STYLE}
              formatter={(v: number) => [`${v} 款`, "共现"]}
            />
          </Sankey>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function MultiComboStackedChart({
  combos,
  onPick,
}: {
  combos: MultiComboItem[];
  onPick: (combo: MultiComboItem) => void;
}) {
  const { rows, segments } = useMemo(() => buildStacked4Tag(combos, 8), [combos]);
  if (rows.length === 0 || segments.length === 0) return null;

  return (
    <div className="multi-chart-block">
      <h3 className="subhead">前两标签 × 后两标签 · 堆叠条</h3>
      <p className="hint chart-meta">每组=前两个标签固定 · 色块=后两个标签子组合 · 点击图例区域查列表</p>
      <div className="chart-box h-320">
        <ResponsiveContainer>
          <BarChart data={rows} layout="vertical" margin={{ left: 4, right: 16, top: 4, bottom: 4 }}>
            <CartesianGrid stroke={CHART_GRID} strokeDasharray="3 3" horizontal={false} />
            <XAxis type="number" stroke={CHART_AXIS} allowDecimals={false} />
            <YAxis
              type="category"
              dataKey="group"
              width={140}
              stroke={CHART_AXIS}
              tick={{ fontSize: 10 }}
            />
            <Tooltip
              contentStyle={TOOLTIP_STYLE}
              formatter={(v: number, name: string) => [`${v} 款`, name]}
            />
            {segments.map((seg, i) => (
              <Bar
                key={seg}
                dataKey={seg}
                stackId="a"
                fill={STACK_COLORS[i % STACK_COLORS.length]}
                name={seg}
                radius={i === segments.length - 1 ? [0, 4, 4, 0] : undefined}
                cursor="pointer"
                onClick={(rowData) => {
                  const row = rowData as StackedRow;
                  const val = row[seg];
                  if (typeof val !== "number" || val <= 0) return;
                  const match = combos.find(
                    (c) =>
                      c.tags.length >= 4 &&
                      `${c.tags[0]} + ${c.tags[1]}` === row.fullGroup &&
                      `${c.tags[2]} + ${c.tags[3]}` === seg,
                  );
                  if (match) onPick(match);
                }}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="stack-legend">
        {segments.map((seg, i) => (
          <span key={seg} className="stack-legend-item">
            <span
              className="stack-legend-swatch"
              style={{ background: STACK_COLORS[i % STACK_COLORS.length] }}
            />
            {shortLabel(seg, 24)}
          </span>
        ))}
      </div>
    </div>
  );
}
