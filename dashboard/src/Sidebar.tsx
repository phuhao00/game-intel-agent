import { PLATFORM_IDS, PLATFORM_NAMES, shortDateTime, type CrawlStatus } from "./api";

export type ViewId =
  | "overview"
  | "market"
  | "invest"
  | "ua"
  | "industry"
  | "news"
  | "history"
  | "tags"
  | "combos"
  | "compare"
  | "rankings"
  | "catalog"
  | "data";

type NavItem = { id: ViewId; label: string; desc: string };

const NAV_BY_ID: Record<ViewId, Omit<NavItem, "id">> = {
  overview: { label: "总览", desc: "指标与快览" },
  market: { label: "市场地图", desc: "什么类型有市场，按角色一眼看懂" },
  invest: { label: "投资机会", desc: "30 秒看懂该投什么方向" },
  combos: { label: "类型实验室", desc: "玩法组合洞察" },
  tags: { label: "趋势", desc: "标签与预测" },
  ua: { label: "买量情报", desc: "平台·趋势·推荐" },
  industry: { label: "行业情报", desc: "制作人·方向·公司动向" },
  news: { label: "资讯", desc: "多平台资讯流" },
  history: { label: "曲线", desc: "价格评分在线" },
  compare: { label: "比价", desc: "跨平台对比" },
  rankings: { label: "排行", desc: "多平台榜单" },
  catalog: { label: "目录", desc: "游戏库浏览" },
  data: { label: "数据管理", desc: "库统计与 CRUD" },
};

const NAV_GROUPS: { title: string; ids: ViewId[] }[] = [
  { title: "洞察", ids: ["overview", "market", "invest", "combos", "tags", "ua", "industry"] },
  { title: "数据", ids: ["news", "history", "compare", "rankings", "catalog"] },
  { title: "系统", ids: ["data"] },
];

/** 扁平导航列表，供顶栏标题等使用 */
export const NAV: NavItem[] = NAV_GROUPS.flatMap((g) =>
  g.ids.map((id) => ({ id, ...NAV_BY_ID[id] })),
);

const PLATFORM_LIST = "Steam · Epic · TapTap · GOG · Xbox · PSN · itch";
const PLATFORM_TIP = `${PLATFORM_LIST}\n仅真实爬取 · 无演示造数 · 多平台并行`;

function crawlStatusLabel(status: CrawlStatus | null): string {
  if (status?.current_job?.status === "queued") return "排队";
  if (status?.current_job?.status === "running") return "运行中";
  if (status?.last_job?.status === "failed") return "失败";
  if (status?.last_job?.status === "success") return "成功";
  return "空闲";
}

type PlatChip = {
  id: string;
  label: string;
  state: "idle" | "queued" | "running" | "done" | "failed";
  title: string;
};

function platformChips(status: CrawlStatus | null): PlatChip[] {
  const job =
    status?.current_job?.status === "running" || status?.current_job?.status === "queued"
      ? status.current_job
      : status?.last_job;
  const results = job?.results;
  return PLATFORM_IDS.map((id) => {
    const label = PLATFORM_NAMES[id] ?? id;
    if (!results || typeof results !== "object") {
      return { id, label, state: "idle" as const, title: `${label}：暂无任务结果` };
    }
    const raw = (results as Record<string, CrawlPlatformLike>)[id];
    if (!raw) {
      return { id, label, state: "idle" as const, title: `${label}：未参与本次任务` };
    }
    const st = raw.status || (raw.ok === true ? "done" : raw.ok === false ? "failed" : "idle");
    let state: PlatChip["state"] = "idle";
    if (st === "failed" || raw.ok === false) state = "failed";
    else if (st === "running") state = "running";
    else if (st === "queued") state = "queued";
    else if (st === "done" || raw.ok === true) state = "done";
    const err = raw.error ? ` — ${raw.error}` : "";
    const added =
      typeof raw.games_added === "number" ? ` · +${raw.games_added} 款` : "";
    const retry = raw.retries || raw.retry ? ` · 已重试` : "";
    return {
      id,
      label,
      state,
      title: `${label}: ${state}${added}${retry}${err}`,
    };
  });
}

type CrawlPlatformLike = {
  status?: string;
  ok?: boolean | null;
  error?: string;
  games_added?: number;
  retries?: number;
  retry?: number;
};

type SidebarProps = {
  view: ViewId;
  onViewChange: (view: ViewId) => void;
  crawlStatus: CrawlStatus | null;
  crawlBusy: boolean;
  crawlMsg: string | null;
  onTriggerCrawl: () => void;
};

export function Sidebar({
  view,
  onViewChange,
  crawlStatus,
  crawlBusy,
  crawlMsg,
  onTriggerCrawl,
}: SidebarProps) {
  const updating =
    crawlBusy ||
    crawlStatus?.busy ||
    crawlStatus?.current_job?.status === "queued" ||
    crawlStatus?.current_job?.status === "running";

  const chips = platformChips(crawlStatus);
  const lastAt = crawlStatus?.last_success_at ?? crawlStatus?.last_job?.finished_at ?? null;
  const summaryParts = [
    `状态 ${crawlStatusLabel(crawlStatus)}`,
    lastAt ? `上次 ${shortDateTime(lastAt)}` : "尚未成功",
    crawlStatus?.schedule_enabled
      ? `定时 ${crawlStatus.interval_minutes} 分`
      : "定时关",
  ];
  if (crawlStatus?.max_concurrency) {
    summaryParts.push(`并发 ${crawlStatus.max_concurrency}`);
  }
  const summaryLine = crawlMsg ?? summaryParts.join(" · ");
  const itchHint = crawlStatus?.itch_proxy_hint;

  return (
    <aside className="sidebar">
      <div className="side-brand">
        <div className="logo-mark">GI</div>
        <div>
          <strong>Game Intel</strong>
          <span>游戏情报看板</span>
        </div>
      </div>

      <nav className="side-nav scrollbar-dark" aria-label="主导航">
        {NAV_GROUPS.map((group) => (
          <div key={group.title} className="nav-group">
            <div className="nav-group-title">{group.title}</div>
            {group.ids.map((id) => {
              const item = NAV_BY_ID[id];
              return (
                <button
                  key={id}
                  type="button"
                  className={`nav-item${view === id ? " active" : ""}`}
                  title={item.desc}
                  onClick={() => onViewChange(id)}
                >
                  <span className="nav-label">{item.label}</span>
                </button>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="side-foot">
        <button
          type="button"
          className="btn-crawl"
          disabled={updating}
          onClick={onTriggerCrawl}
        >
          {updating ? "更新中…" : "立即更新"}
        </button>
        <p className="crawl-status-line muted" title={summaryLine}>
          {summaryLine}
        </p>
        <div className="plat-chip-row" aria-label="分平台爬取状态">
          {chips.map((c) => (
            <span
              key={c.id}
              className={`plat-chip plat-${c.state}`}
              title={c.title}
            >
              {c.label}
            </span>
          ))}
        </div>
        {itchHint ? (
          <p className="itch-proxy-hint muted" title={itchHint}>
            itch：需代理（未配置）
          </p>
        ) : (
          <p className="crawl-platforms muted" title={PLATFORM_TIP}>
            {PLATFORM_LIST}
          </p>
        )}
      </div>
    </aside>
  );
}
