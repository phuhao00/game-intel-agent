import { useCallback, useEffect, useMemo, useState } from "react";
import {
  api,
  PLATFORM_IDS,
  PLATFORM_NAMES,
  shortDateTime,
  type DbStats,
  type DbTableList,
} from "./api";
import { EmptyState, ErrorPanel, SkeletonBlock } from "./feedback";

const CORE_TABLES = [
  "games",
  "news_items",
  "price_snapshots",
  "ratings",
  "tags",
  "rankings",
] as const;

const FIELD_LABELS: Record<string, string> = {
  title: "标题",
  platform: "平台",
  platform_id: "平台 ID",
  slug: "Slug",
  developer: "开发商",
  publisher: "发行商",
  release_date: "发售日",
  description: "简介",
  cover_url: "封面 URL",
  store_url: "商店 URL",
  game_id: "游戏 ID",
  price: "现价",
  original_price: "原价",
  discount_pct: "折扣%",
  currency: "货币",
  is_free: "免费(0/1)",
  score: "评分",
  max_score: "满分",
  review_count: "评价数",
  review_label: "评价标签",
  source: "来源",
  tag: "标签",
  tag_type: "标签类型",
  category: "分类",
  rank: "名次",
  extra_json: "扩展 JSON",
  url: "链接",
  summary: "摘要",
  published_at: "发布时间",
  player_count: "在线人数",
  canonical_title: "规范标题",
  steam_id: "Steam ID",
  epic_namespace: "Epic Namespace",
  epic_offer_id: "Epic Offer",
  taptap_id: "TapTap ID",
  confidence: "置信度",
};

function labelOf(field: string) {
  return FIELD_LABELS[field] ?? field;
}

function cellText(v: unknown): string {
  if (v == null) return "—";
  if (typeof v === "object") return JSON.stringify(v);
  const s = String(v);
  return s.length > 80 ? `${s.slice(0, 80)}…` : s;
}

function parseFormValue(key: string, raw: string): unknown {
  const trimmed = raw.trim();
  if (trimmed === "") return null;
  if (
    [
      "game_id",
      "is_free",
      "review_count",
      "rank",
      "player_count",
      "discount_pct",
      "price",
      "original_price",
      "score",
      "max_score",
      "confidence",
    ].includes(key)
  ) {
    const n = Number(trimmed);
    return Number.isFinite(n) ? n : trimmed;
  }
  return trimmed;
}

type ConfirmState =
  | { kind: "delete"; id: number; cascade?: boolean; related?: Record<string, number>; message?: string }
  | { kind: "batch"; cascade?: boolean }
  | { kind: "truncate" }
  | { kind: "seed" }
  | null;

export function DataAdminPanel() {
  const [stats, setStats] = useState<DbStats | null>(null);
  const [statsLoading, setStatsLoading] = useState(true);
  const [statsError, setStatsError] = useState<string | null>(null);

  const [table, setTable] = useState<string>("games");
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [qApplied, setQApplied] = useState("");
  const [platform, setPlatform] = useState<string>("all");
  const [list, setList] = useState<DbTableList | null>(null);
  const [listLoading, setListLoading] = useState(false);
  const [listError, setListError] = useState<string | null>(null);

  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [drawerMode, setDrawerMode] = useState<"create" | "edit" | null>(null);
  const [editRow, setEditRow] = useState<Record<string, unknown> | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<ConfirmState>(null);

  const meta = stats?.table_meta[table];
  const writable = list?.writable ?? meta?.writable ?? [];
  const required = list?.required ?? meta?.required ?? [];

  const loadStats = useCallback(async () => {
    setStatsLoading(true);
    setStatsError(null);
    try {
      const s = await api.dbStats();
      setStats(s);
    } catch (e) {
      setStatsError(e instanceof Error ? e.message : String(e));
    } finally {
      setStatsLoading(false);
    }
  }, []);

  const loadList = useCallback(async () => {
    setListLoading(true);
    setListError(null);
    try {
      const res = await api.dbTableList({
        table,
        page,
        page_size: 20,
        q: qApplied || undefined,
        platform: platform === "all" ? undefined : platform,
      });
      setList(res);
      setSelected(new Set());
    } catch (e) {
      setListError(e instanceof Error ? e.message : String(e));
      setList(null);
    } finally {
      setListLoading(false);
    }
  }, [table, page, qApplied, platform]);

  useEffect(() => {
    void loadStats();
  }, [loadStats]);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  const columns = useMemo(() => {
    if (!list?.items.length) {
      return ["id", ...writable].slice(0, 8);
    }
    const keys = Object.keys(list.items[0]);
    const preferred = ["id", ...writable.filter((w) => keys.includes(w))];
    const rest = keys.filter((k) => !preferred.includes(k));
    return [...preferred, ...rest].slice(0, 10);
  }, [list, writable]);

  const totalPages = list ? Math.max(1, Math.ceil(list.total / list.page_size)) : 1;

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 3200);
  };

  const runJunkCleanup = async () => {
    setBusy(true);
    try {
      const res = await api.dbCleanupJunkTags();
      showToast(res.message);
      await loadStats();
      if (table === "tags") await loadList();
    } catch (e) {
      showToast(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const openCreate = () => {
    const init: Record<string, string> = {};
    for (const f of writable) init[f] = "";
    if (writable.includes("platform")) init.platform = "steam";
    if (writable.includes("tag_type")) init.tag_type = "tag";
    if (writable.includes("currency")) init.currency = "CNY";
    if (writable.includes("source")) init.source = "manual";
    if (writable.includes("category")) init.category = "hot";
    setForm(init);
    setEditRow(null);
    setDrawerMode("create");
  };

  const openEdit = (row: Record<string, unknown>) => {
    const init: Record<string, string> = {};
    for (const f of writable) {
      const v = row[f];
      init[f] = v == null ? "" : String(v);
    }
    setForm(init);
    setEditRow(row);
    setDrawerMode("edit");
  };

  const buildPayload = (): Record<string, unknown> => {
    const data: Record<string, unknown> = {};
    for (const key of writable) {
      data[key] = parseFormValue(key, form[key] ?? "");
    }
    return data;
  };

  const submitForm = async () => {
    setBusy(true);
    try {
      const data = buildPayload();
      if (drawerMode === "create") {
        await api.dbCreate(table, data);
        showToast("新增成功");
      } else if (drawerMode === "edit" && editRow) {
        await api.dbUpdate(table, Number(editRow.id), data);
        showToast("更新成功");
      }
      setDrawerMode(null);
      await Promise.all([loadStats(), loadList()]);
    } catch (e) {
      showToast(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const requestDelete = async (id: number, forceCascade = false) => {
    setBusy(true);
    try {
      const res = await api.dbDelete(table, id, forceCascade);
      if (res.needs_confirm) {
        setConfirm({
          kind: "delete",
          id,
          cascade: true,
          related: res.related,
          message: res.message,
        });
        return;
      }
      if (res.ok) {
        showToast(`已删除 #${id}`);
        setConfirm(null);
        await Promise.all([loadStats(), loadList()]);
      }
    } catch (e) {
      showToast(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const runConfirm = async () => {
    if (!confirm) return;
    setBusy(true);
    try {
      if (confirm.kind === "delete") {
        await requestDelete(confirm.id, !!confirm.cascade);
        return;
      }
      if (confirm.kind === "batch") {
        const ids = [...selected];
        const res = await api.dbBatchDelete(table, ids, !!confirm.cascade);
        if (!res.ok && res.blocked.length) {
          setConfirm({ kind: "batch", cascade: true });
          showToast(
            res.blocked[0]?.message ??
              `有 ${res.blocked.length} 条需确认级联删除，请再次确认`,
          );
          return;
        }
        showToast(`已批量删除 ${res.deleted} 条`);
        setConfirm(null);
        await Promise.all([loadStats(), loadList()]);
      } else if (confirm.kind === "truncate") {
        const res = await api.dbTruncate(table, true);
        showToast(`已清空 ${res.table}（${res.deleted} 条）`);
        setConfirm(null);
        setPage(1);
        await Promise.all([loadStats(), loadList()]);
      } else if (confirm.kind === "seed") {
        await api.dbSeed(true);
        showToast("已强制写入演示数据（FORCE_DEMO_SEED=1）");
        setConfirm(null);
        setPage(1);
        await Promise.all([loadStats(), loadList()]);
      }
    } catch (e) {
      showToast(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const toggleSelect = (id: number) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleAll = () => {
    if (!list?.items.length) return;
    if (selected.size === list.items.length) {
      setSelected(new Set());
      return;
    }
    setSelected(new Set(list.items.map((r) => Number(r.id))));
  };

  const platformCount = (rows: { platform: string; count: number }[], p: string) => {
    const key = p.toLowerCase();
    const hit = rows.find((r) => (r.platform || "").toLowerCase() === key);
    return hit?.count ?? 0;
  };

  /** Merge known platforms + any extras from API (e.g. unknown / legacy casing). */
  const distRows = (rows: { platform: string; count: number }[]) => {
    const seen = new Set<string>();
    const out: { platform: string; label: string; count: number }[] = [];
    for (const id of PLATFORM_IDS) {
      seen.add(id);
      out.push({
        platform: id,
        label: PLATFORM_NAMES[id] ?? id,
        count: platformCount(rows, id),
      });
    }
    for (const r of rows) {
      const key = (r.platform || "unknown").toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({
        platform: key,
        label: PLATFORM_NAMES[key] ?? (key === "unknown" ? "未知/空" : r.platform || "未知/空"),
        count: r.count,
      });
    }
    return out;
  };

  if (statsError && !stats) {
    return <ErrorPanel message={statsError} onRetry={() => void loadStats()} />;
  }

  return (
    <div className="view-stack data-admin">
      {toast ? <div className="db-toast">{toast}</div> : null}

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>数据量总览</h2>
            <p className="hint">SQLite 库文件与各表记录数 · 刷新后同步最新入库状态</p>
          </div>
          <div className="toolbar tight">
            <button type="button" className="btn ghost" onClick={() => void loadStats()} disabled={statsLoading}>
              {statsLoading ? "刷新中…" : "刷新统计"}
            </button>
            <button
              type="button"
              className="btn ghost"
              disabled={busy}
              title="删除 Family Sharing / 云存档 / Steam 成就等平台功能垃圾标签"
              onClick={() => void runJunkCleanup()}
            >
              清理垃圾标签
            </button>
            {stats?.demo_seed_enabled ? (
              <button
                type="button"
                className="btn ghost danger-text"
                onClick={() => setConfirm({ kind: "seed" })}
                title="FORCE_DEMO_SEED=1 已开启，将写入演示假数据"
              >
                强制 Seed
              </button>
            ) : (
              <span className="muted small seed-hint" title="默认禁止造数，请用侧栏「立即更新」爬取真实数据">
                演示造数已关闭 · 请用「立即更新」爬真数据
              </span>
            )}
          </div>
        </div>

        {statsLoading && !stats ? (
          <SkeletonBlock rows={5} tall />
        ) : stats ? (
          <>
            <div className="db-path-row">
              <div>
                <span className="muted">库路径</span>
                <code className="db-path">{stats.db_path}</code>
              </div>
              <div>
                <span className="muted">大小</span>
                <strong>{stats.size_human}</strong>
              </div>
            </div>

            <div className="stats db-stats-grid">
              {stats.tables.map((t) => (
                <button
                  key={t.name}
                  type="button"
                  className={`stat clickable-stat${table === t.name ? " on" : ""}`}
                  onClick={() => {
                    if (t.manageable) {
                      setTable(t.name);
                      setPage(1);
                      setQ("");
                      setQApplied("");
                    }
                  }}
                  disabled={!t.manageable}
                  title={t.manageable ? `管理 ${t.label}` : t.label}
                >
                  <div className="label">{t.label}</div>
                  <div className="value">{t.count.toLocaleString()}</div>
                  <div className="muted small">{t.name}</div>
                </button>
              ))}
            </div>

            <div className="grid db-dist-grid">
              <article className="sub-panel">
                <h3>游戏 · 平台分布</h3>
                <ul className="dist-list">
                  {distRows(stats.games_by_platform).map((row) => (
                    <li key={row.platform}>
                      <span>{row.label}</span>
                      <strong>{row.count}</strong>
                    </li>
                  ))}
                </ul>
                {stats.games_platform_ok === false ? (
                  <p className="muted small warn-text">
                    平台合计 {stats.games_platform_sum ?? "?"} ≠ 游戏总数，请刷新或检查 platform 字段
                  </p>
                ) : (
                  <p className="muted small">
                    合计{" "}
                    {(
                      stats.games_platform_sum ??
                      stats.games_by_platform.reduce((a, r) => a + r.count, 0)
                    ).toLocaleString()}{" "}
                    · 与游戏表一致
                  </p>
                )}
              </article>
              <article className="sub-panel">
                <h3>资讯 · 平台分布</h3>
                <ul className="dist-list">
                  {distRows(stats.news_by_platform).map((row) => (
                    <li key={row.platform}>
                      <span>{row.label}</span>
                      <strong>{row.count}</strong>
                    </li>
                  ))}
                </ul>
              </article>
              <article className="sub-panel">
                <h3>最近入库 / 更新</h3>
                <ul className="dist-list compact">
                  <li>
                    <span>游戏更新</span>
                    <span className="muted">{shortDateTime(stats.recent.games_updated_at) || "—"}</span>
                  </li>
                  <li>
                    <span>游戏创建</span>
                    <span className="muted">{shortDateTime(stats.recent.games_created_at) || "—"}</span>
                  </li>
                  <li>
                    <span>资讯抓取</span>
                    <span className="muted">{shortDateTime(stats.recent.news_captured_at) || "—"}</span>
                  </li>
                  <li>
                    <span>价格快照</span>
                    <span className="muted">{shortDateTime(stats.recent.price_captured_at) || "—"}</span>
                  </li>
                  <li>
                    <span>评分快照</span>
                    <span className="muted">{shortDateTime(stats.recent.ratings_captured_at) || "—"}</span>
                  </li>
                  <li>
                    <span>排行快照</span>
                    <span className="muted">{shortDateTime(stats.recent.rankings_captured_at) || "—"}</span>
                  </li>
                </ul>
              </article>
            </div>
          </>
        ) : null}
      </section>

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>表数据管理</h2>
            <p className="hint">
              白名单表 CRUD · 删游戏会提示级联关联 · 当前：{list?.label ?? table}
            </p>
          </div>
        </div>

        <div className="toolbar db-table-tabs">
          {(CORE_TABLES as readonly string[])
            .concat(
              (stats?.manageable_tables ?? []).filter(
                (t) => !(CORE_TABLES as readonly string[]).includes(t),
              ),
            )
            .map((name) => (
              <button
                key={name}
                type="button"
                className={`chip toggle${table === name ? " on" : ""}`}
                onClick={() => {
                  setTable(name);
                  setPage(1);
                  setQ("");
                  setQApplied("");
                  setPlatform("all");
                }}
              >
                {stats?.table_meta[name]?.label ?? name}
              </button>
            ))}
        </div>

        <div className="toolbar">
          <div className="search">
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  setPage(1);
                  setQApplied(q.trim());
                }
              }}
              placeholder="关键词筛选"
              aria-label="关键词"
            />
            <button
              type="button"
              className="btn"
              onClick={() => {
                setPage(1);
                setQApplied(q.trim());
              }}
            >
              查询
            </button>
          </div>
          {meta?.platform_col ? (
            <div className="seg" role="group" aria-label="平台">
              {(
                [
                  ["all", "全部"],
                  ...PLATFORM_IDS.map((id) => [id, PLATFORM_NAMES[id]] as const),
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  className={`seg-btn${platform === id ? " on" : ""}`}
                  onClick={() => {
                    setPlatform(id);
                    setPage(1);
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
          ) : null}
          <button type="button" className="btn" onClick={openCreate}>
            新增
          </button>
          <button
            type="button"
            className="btn ghost"
            disabled={!selected.size}
            onClick={() => setConfirm({ kind: "batch" })}
          >
            批量删除 ({selected.size})
          </button>
          <button
            type="button"
            className="btn ghost danger-text"
            onClick={() => setConfirm({ kind: "truncate" })}
          >
            清空本表
          </button>
        </div>

        {listError ? (
          <div className="inline-error">
            <span>{listError}</span>
            <button type="button" className="btn ghost" onClick={() => void loadList()}>
              重试
            </button>
          </div>
        ) : null}

        {listLoading ? (
          <SkeletonBlock rows={8} tall />
        ) : !list || list.items.length === 0 ? (
          <EmptyState
            title="暂无数据"
            hint="可点击「新增」手动写入，或先跑爬虫 / Seed"
            action={
              <button type="button" className="btn" onClick={openCreate}>
                新增一条
              </button>
            }
          />
        ) : (
          <>
            <div className="db-table-wrap">
              <table className="db-table">
                <thead>
                  <tr>
                    <th>
                      <input
                        type="checkbox"
                        checked={selected.size === list.items.length && list.items.length > 0}
                        onChange={toggleAll}
                        aria-label="全选"
                      />
                    </th>
                    {columns.map((c) => (
                      <th key={c}>{c === "id" ? "ID" : labelOf(c)}</th>
                    ))}
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {list.items.map((row) => {
                    const id = Number(row.id);
                    return (
                      <tr key={id}>
                        <td>
                          <input
                            type="checkbox"
                            checked={selected.has(id)}
                            onChange={() => toggleSelect(id)}
                            aria-label={`选择 ${id}`}
                          />
                        </td>
                        {columns.map((c) => (
                          <td key={c} title={row[c] == null ? "" : String(row[c])}>
                            {cellText(row[c])}
                          </td>
                        ))}
                        <td className="db-actions">
                          <button type="button" className="link-btn" onClick={() => openEdit(row)}>
                            编辑
                          </button>
                          <button
                            type="button"
                            className="link-btn danger-text"
                            onClick={() => setConfirm({ kind: "delete", id })}
                          >
                            删除
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="pager">
              <span className="muted">
                共 {list.total} 条 · 第 {list.page}/{totalPages} 页
              </span>
              <div className="toolbar tight">
                <button
                  type="button"
                  className="btn ghost"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  上一页
                </button>
                <button
                  type="button"
                  className="btn ghost"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  下一页
                </button>
              </div>
            </div>
          </>
        )}
      </section>

      {drawerMode ? (
        <div className="drawer-root" role="dialog" aria-modal="true">
          <button
            type="button"
            className="drawer-backdrop"
            aria-label="关闭"
            onClick={() => setDrawerMode(null)}
          />
          <aside className="drawer-panel db-form-drawer">
            <header className="drawer-head">
              <h3>
                {drawerMode === "create" ? "新增" : "编辑"} · {list?.label ?? table}
              </h3>
              <button type="button" className="icon-btn" onClick={() => setDrawerMode(null)}>
                ✕
              </button>
            </header>
            <div className="drawer-body">
              <div className="db-form">
                {writable.map((field) => (
                  <label key={field} className="field">
                    <span>
                      {labelOf(field)}
                      {required.includes(field) ? <em className="req">*</em> : null}
                    </span>
                    {field === "platform" ? (
                      <select
                        value={form[field] ?? ""}
                        onChange={(e) => setForm((s) => ({ ...s, [field]: e.target.value }))}
                      >
                        {PLATFORM_IDS.map((id) => (
                          <option key={id} value={id}>
                            {PLATFORM_NAMES[id]}
                          </option>
                        ))}
                      </select>
                    ) : field === "tag_type" ? (
                      <select
                        value={form[field] ?? "tag"}
                        onChange={(e) => setForm((s) => ({ ...s, [field]: e.target.value }))}
                      >
                        <option value="tag">tag</option>
                        <option value="genre">genre</option>
                        <option value="category">category</option>
                      </select>
                    ) : field === "description" || field === "summary" || field === "extra_json" ? (
                      <textarea
                        rows={3}
                        value={form[field] ?? ""}
                        onChange={(e) => setForm((s) => ({ ...s, [field]: e.target.value }))}
                      />
                    ) : (
                      <input
                        value={form[field] ?? ""}
                        onChange={(e) => setForm((s) => ({ ...s, [field]: e.target.value }))}
                      />
                    )}
                  </label>
                ))}
              </div>
              <div className="drawer-actions">
                <button type="button" className="btn" disabled={busy} onClick={() => void submitForm()}>
                  {busy ? "提交中…" : "保存"}
                </button>
                <button type="button" className="btn ghost" onClick={() => setDrawerMode(null)}>
                  取消
                </button>
              </div>
            </div>
          </aside>
        </div>
      ) : null}

      {confirm ? (
        <div className="drawer-root confirm-root" role="alertdialog" aria-modal="true">
          <button
            type="button"
            className="drawer-backdrop"
            aria-label="关闭"
            onClick={() => setConfirm(null)}
          />
          <div className="confirm-dialog">
            <h3>确认操作</h3>
            {confirm.kind === "delete" ? (
              <>
                <p>
                  {confirm.cascade
                    ? confirm.message ??
                      `确定级联删除游戏 #${confirm.id} 及其关联记录？`
                    : `确定删除 ${table} #${confirm.id}？此操作不可撤销。`}
                </p>
                {confirm.related ? (
                  <ul className="muted small">
                    {Object.entries(confirm.related).map(([k, v]) =>
                      v > 0 ? (
                        <li key={k}>
                          {k}: {v}
                        </li>
                      ) : null,
                    )}
                  </ul>
                ) : null}
              </>
            ) : null}
            {confirm.kind === "batch" ? (
              <p>
                {confirm.cascade
                  ? `选中记录含游戏关联数据，确认级联批量删除 ${selected.size} 条？`
                  : `确定批量删除选中的 ${selected.size} 条记录？`}
              </p>
            ) : null}
            {confirm.kind === "truncate" ? (
              <p>
                危险：将<strong>清空整表</strong> <code>{table}</code>，需二次确认。确定继续？
              </p>
            ) : null}
            {confirm.kind === "seed" ? (
              <p>
                将清空相关演示数据并重新写入假游戏/标签。仅用于本地演示，确定继续？
              </p>
            ) : null}
            <div className="drawer-actions">
              <button
                type="button"
                className="btn danger"
                disabled={busy}
                onClick={() => {
                  if (confirm.kind === "delete" && !confirm.cascade) {
                    void requestDelete(confirm.id, false);
                  } else {
                    void runConfirm();
                  }
                }}
              >
                {busy ? "处理中…" : "确认"}
              </button>
              <button type="button" className="btn ghost" onClick={() => setConfirm(null)}>
                取消
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
