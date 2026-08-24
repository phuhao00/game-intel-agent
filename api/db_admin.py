"""Safe SQLite admin — whitelist tables/columns, parameterized SQL, self-managed connections."""

from __future__ import annotations

import os
import sqlite3
from typing import Any

from fastapi import HTTPException

from api.db import connect, db_path
from api.platforms import PLATFORMS


def _demo_seed_enabled() -> bool:
    return os.environ.get("FORCE_DEMO_SEED", "").strip().lower() in {"1", "true", "yes"}


_PLATFORM_DIST_TABLES = frozenset({"games", "news_items"})


def platform_distribution(conn: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    """Count rows by normalized platform (lower/trim); unknown/NULL → 'unknown'.

    Always includes every known platform (count may be 0), then any extras.
    """
    if table not in _PLATFORM_DIST_TABLES:
        raise ValueError(f"unsupported platform distribution table: {table}")
    raw = conn.execute(
        f"""
        SELECT
            CASE
                WHEN platform IS NULL OR trim(platform) = '' THEN 'unknown'
                ELSE lower(trim(platform))
            END AS platform,
            COUNT(*) AS count
        FROM {table}
        GROUP BY 1
        ORDER BY platform
        """
    ).fetchall()
    counts: dict[str, int] = {str(r["platform"]): int(r["count"]) for r in raw}
    out: list[dict[str, Any]] = [
        {"platform": p, "count": counts.pop(p, 0)} for p in PLATFORMS
    ]
    for p, c in sorted(counts.items()):
        out.append({"platform": p, "count": c})
    return out

TABLE_META: dict[str, dict[str, Any]] = {
    "games": {
        "label": "游戏",
        "writable": [
            "title",
            "platform",
            "platform_id",
            "slug",
            "developer",
            "publisher",
            "release_date",
            "description",
            "cover_url",
            "store_url",
        ],
        "required": ["title", "platform", "platform_id"],
        "search_cols": ["title", "platform_id", "developer", "publisher", "slug"],
        "platform_col": "platform",
        "order": "updated_at DESC, id DESC",
        "cascade_hint": True,
    },
    "news_items": {
        "label": "资讯",
        "writable": [
            "game_id",
            "platform",
            "platform_id",
            "title",
            "url",
            "summary",
            "published_at",
        ],
        "required": ["platform", "title"],
        "search_cols": ["title", "summary", "url", "platform_id"],
        "platform_col": "platform",
        "order": "COALESCE(published_at, captured_at) DESC, id DESC",
        "cascade_hint": False,
    },
    "price_snapshots": {
        "label": "价格快照",
        "writable": [
            "game_id",
            "price",
            "original_price",
            "discount_pct",
            "currency",
            "is_free",
            "captured_at",
        ],
        "required": ["game_id"],
        "search_cols": ["currency"],
        "platform_col": None,
        "order": "captured_at DESC, id DESC",
        "join_game": True,
        "cascade_hint": False,
    },
    "ratings": {
        "label": "评分",
        "writable": [
            "game_id",
            "score",
            "max_score",
            "review_count",
            "review_label",
            "source",
            "captured_at",
        ],
        "required": ["game_id", "source"],
        "search_cols": ["source", "review_label"],
        "platform_col": None,
        "order": "captured_at DESC, id DESC",
        "join_game": True,
        "cascade_hint": False,
    },
    "tags": {
        "label": "标签",
        "writable": ["game_id", "tag", "tag_type"],
        "required": ["game_id", "tag"],
        "search_cols": ["tag", "tag_type"],
        "platform_col": None,
        "order": "id DESC",
        "join_game": True,
        "cascade_hint": False,
    },
    "rankings": {
        "label": "排行榜",
        "writable": [
            "platform",
            "category",
            "rank",
            "game_id",
            "platform_id",
            "title",
            "score",
            "extra_json",
            "captured_at",
        ],
        "required": ["category", "rank", "platform_id"],
        "search_cols": ["title", "category", "platform_id"],
        "platform_col": "platform",
        "order": "captured_at DESC, rank ASC, id DESC",
        "cascade_hint": False,
    },
    "player_stats": {
        "label": "在线人数",
        "writable": ["game_id", "player_count", "source", "captured_at"],
        "required": ["game_id"],
        "search_cols": ["source"],
        "platform_col": None,
        "order": "captured_at DESC, id DESC",
        "join_game": True,
        "cascade_hint": False,
    },
    "game_links": {
        "label": "跨平台关联",
        "writable": [
            "canonical_title",
            "steam_id",
            "epic_namespace",
            "epic_offer_id",
            "taptap_id",
            "confidence",
        ],
        "required": ["canonical_title"],
        "search_cols": ["canonical_title", "steam_id", "taptap_id", "epic_offer_id"],
        "platform_col": None,
        "order": "id DESC",
        "cascade_hint": False,
    },
    "combo_ideas": {
        "label": "组合创意",
        "writable": ["title", "tags_csv", "rationale", "source", "score_hint"],
        "required": ["title", "tags_csv"],
        "search_cols": ["title", "tags_csv", "rationale", "source"],
        "platform_col": None,
        "order": "updated_at DESC, id DESC",
        "cascade_hint": False,
    },
}

# All tables shown in stats (manageable subset = TABLE_META keys).
COUNT_TABLES: list[tuple[str, str]] = [
    ("games", "游戏"),
    ("price_snapshots", "价格快照"),
    ("ratings", "评分"),
    ("tags", "标签"),
    ("news_items", "资讯"),
    ("player_stats", "在线人数"),
    ("rankings", "排行榜"),
    ("game_links", "跨平台关联"),
    ("combo_ideas", "组合创意"),
]


def _meta(table: str) -> dict[str, Any]:
    if table not in TABLE_META:
        raise HTTPException(
            status_code=404,
            detail=f"表不在白名单: {table}，可选: {', '.join(TABLE_META)}",
        )
    return TABLE_META[table]


def _row(r: sqlite3.Row | None) -> dict[str, Any]:
    return dict(r) if r is not None else {}


def _format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


def _related_counts(conn: sqlite3.Connection, game_id: int) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table in (
        "price_snapshots",
        "ratings",
        "tags",
        "player_stats",
        "news_items",
        "rankings",
    ):
        counts[table] = int(
            conn.execute(
                f"SELECT COUNT(*) AS c FROM {table} WHERE game_id=?",
                (game_id,),
            ).fetchone()["c"]
        )
    return counts


def get_db_stats() -> dict[str, Any]:
    path = db_path()
    conn = connect()
    try:
        tables = []
        for name, label in COUNT_TABLES:
            try:
                count = int(conn.execute(f"SELECT COUNT(*) AS c FROM {name}").fetchone()["c"])
            except Exception:
                count = 0
            tables.append(
                {
                    "name": name,
                    "label": label,
                    "count": count,
                    "manageable": name in TABLE_META,
                }
            )

        games_by_platform = platform_distribution(conn, "games")
        news_by_platform = platform_distribution(conn, "news_items")
        games_total = next((t["count"] for t in tables if t["name"] == "games"), 0)
        games_platform_sum = sum(int(r["count"]) for r in games_by_platform)

        recent: dict[str, Any] = {}
        for key, sql in (
            ("games_updated_at", "SELECT MAX(updated_at) AS t FROM games"),
            ("games_created_at", "SELECT MAX(created_at) AS t FROM games"),
            ("news_captured_at", "SELECT MAX(captured_at) AS t FROM news_items"),
            ("price_captured_at", "SELECT MAX(captured_at) AS t FROM price_snapshots"),
            ("ratings_captured_at", "SELECT MAX(captured_at) AS t FROM ratings"),
            ("rankings_captured_at", "SELECT MAX(captured_at) AS t FROM rankings"),
            ("player_captured_at", "SELECT MAX(captured_at) AS t FROM player_stats"),
        ):
            recent[key] = conn.execute(sql).fetchone()["t"]

        size_bytes = path.stat().st_size if path.exists() else 0
        table_meta = {
            name: {
                "label": m["label"],
                "writable": m["writable"],
                "required": m["required"],
                "search_cols": m["search_cols"],
                # join_game 表通过 games.platform 筛选，对 UI 暴露 platform 开关
                "platform_col": m.get("platform_col")
                or ("platform" if m.get("join_game") else None),
                "cascade_hint": bool(m.get("cascade_hint")),
            }
            for name, m in TABLE_META.items()
        }
        return {
            "db_path": str(path),
            "size_bytes": size_bytes,
            "size_human": _format_size(size_bytes),
            "tables": tables,
            "games_by_platform": games_by_platform,
            "news_by_platform": news_by_platform,
            "games_platform_sum": games_platform_sum,
            "games_platform_ok": games_platform_sum == games_total,
            "demo_seed_enabled": _demo_seed_enabled(),
            "recent": recent,
            "manageable_tables": list(TABLE_META.keys()),
            "table_meta": table_meta,
        }
    finally:
        conn.close()


def list_rows(
    table: str,
    *,
    page: int = 1,
    page_size: int = 20,
    q: str | None = None,
    platform: str | None = None,
) -> dict[str, Any]:
    meta = _meta(table)
    join_game = bool(meta.get("join_game"))
    prefix = "t." if join_game else ""

    clauses = ["1=1"]
    params: list[Any] = []

    platform_col = meta.get("platform_col")
    if platform:
        if platform_col and not join_game:
            clauses.append(f"{platform_col} = ?")
            params.append(platform)
        elif join_game:
            clauses.append("g.platform = ?")
            params.append(platform)

    if q and q.strip():
        search_cols = [f"{prefix}{c}" for c in meta["search_cols"]]
        if join_game:
            search_cols.append("g.title")
        like_parts = [f"{c} LIKE ? COLLATE NOCASE" for c in search_cols]
        if like_parts:
            clauses.append("(" + " OR ".join(like_parts) + ")")
            params.extend([f"%{q.strip()}%"] * len(like_parts))

    where = " AND ".join(clauses)
    if join_game:
        from_sql = f"{table} t LEFT JOIN games g ON g.id = t.game_id"
        select_sql = "t.*, g.title AS game_title, g.platform AS game_platform"
        order = ", ".join(
            f"t.{part.strip()}" if "." not in part.strip() else part.strip()
            for part in meta["order"].split(",")
        )
    else:
        from_sql = table
        select_sql = "*"
        order = meta["order"]

    conn = connect()
    try:
        total = int(
            conn.execute(
                f"SELECT COUNT(*) AS c FROM {from_sql} WHERE {where}",
                params,
            ).fetchone()["c"]
        )
        page = max(1, page)
        page_size = max(1, min(page_size, 100))
        offset = (page - 1) * page_size
        rows = conn.execute(
            f"SELECT {select_sql} FROM {from_sql} WHERE {where} "
            f"ORDER BY {order} LIMIT ? OFFSET ?",
            [*params, page_size, offset],
        ).fetchall()
        return {
            "table": table,
            "label": meta["label"],
            "page": page,
            "page_size": page_size,
            "total": total,
            "items": [_row(r) for r in rows],
            "writable": meta["writable"],
            "required": meta["required"],
        }
    finally:
        conn.close()


def create_row(table: str, payload: dict[str, Any]) -> dict[str, Any]:
    meta = _meta(table)
    data: dict[str, Any] = {}
    for key in meta["writable"]:
        if key in payload:
            data[key] = payload[key]
    for req in meta["required"]:
        if data.get(req) is None or data.get(req) == "":
            raise HTTPException(status_code=400, detail=f"缺少必填字段: {req}")

    conn = connect()
    try:
        if table == "games":
            cols = list(data.keys())
            placeholders = ", ".join("?" for _ in cols)
            col_sql = ", ".join(cols)
            values = [data[c] for c in cols]
            cur = conn.execute(
                f"INSERT INTO games ({col_sql}, created_at, updated_at) "
                f"VALUES ({placeholders}, datetime('now'), datetime('now'))",
                values,
            )
        else:
            cols = list(data.keys())
            placeholders = ", ".join("?" for _ in cols)
            col_sql = ", ".join(cols)
            values = [data[c] for c in cols]
            cur = conn.execute(
                f"INSERT INTO {table} ({col_sql}) VALUES ({placeholders})",
                values,
            )
        conn.commit()
        row = conn.execute(f"SELECT * FROM {table} WHERE id=?", (cur.lastrowid,)).fetchone()
        return {"ok": True, "item": _row(row)}
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=400, detail=f"约束冲突: {exc}") from exc
    finally:
        conn.close()


def update_row(table: str, row_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    meta = _meta(table)
    conn = connect()
    try:
        existing = conn.execute(f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail=f"记录不存在: {table}#{row_id}")

        data: dict[str, Any] = {}
        for key in meta["writable"]:
            if key in payload:
                data[key] = payload[key]
        if not data:
            raise HTTPException(status_code=400, detail="没有可更新的字段")

        sets = [f"{k}=?" for k in data]
        values: list[Any] = list(data.values())
        if table == "games":
            sets.append("updated_at=datetime('now')")
        values.append(row_id)
        conn.execute(f"UPDATE {table} SET {', '.join(sets)} WHERE id=?", values)
        conn.commit()
        row = conn.execute(f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone()
        return {"ok": True, "item": _row(row)}
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=400, detail=f"约束冲突: {exc}") from exc
    finally:
        conn.close()


def delete_row(
    table: str,
    row_id: int,
    *,
    confirm_cascade: bool = False,
) -> dict[str, Any]:
    _meta(table)
    conn = connect()
    try:
        existing = conn.execute(f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail=f"记录不存在: {table}#{row_id}")

        related: dict[str, int] = {}
        if table == "games":
            related = _related_counts(conn, row_id)
            if sum(related.values()) > 0 and not confirm_cascade:
                return {
                    "ok": False,
                    "needs_confirm": True,
                    "message": (
                        f"删除游戏「{existing['title']}」将级联删除关联数据"
                        f"（价格/评分/标签/在线），资讯与排行的 game_id 会置空。"
                        f"请确认后重试。"
                    ),
                    "related": related,
                    "item": _row(existing),
                }

        conn.execute(f"DELETE FROM {table} WHERE id=?", (row_id,))
        conn.commit()
        return {
            "ok": True,
            "deleted_id": row_id,
            "table": table,
            "related": related,
        }
    finally:
        conn.close()


def delete_rows_batch(
    table: str,
    ids: list[int],
    *,
    confirm_cascade: bool = False,
) -> dict[str, Any]:
    _meta(table)
    if not ids:
        raise HTTPException(status_code=400, detail="ids 不能为空")

    results: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    deleted = 0

    # Soft-precheck for games without cascade confirm
    if table == "games" and not confirm_cascade:
        conn = connect()
        try:
            for row_id in ids:
                existing = conn.execute(
                    "SELECT * FROM games WHERE id=?", (row_id,)
                ).fetchone()
                if not existing:
                    results.append(
                        {
                            "ok": False,
                            "deleted_id": row_id,
                            "message": f"记录不存在: games#{row_id}",
                        }
                    )
                    continue
                related = _related_counts(conn, row_id)
                if sum(related.values()) > 0:
                    blocked.append(
                        {
                            "ok": False,
                            "needs_confirm": True,
                            "deleted_id": row_id,
                            "message": (
                                f"删除游戏「{existing['title']}」存在关联记录，需确认级联删除"
                            ),
                            "related": related,
                        }
                    )
        finally:
            conn.close()
        if blocked:
            return {
                "ok": False,
                "deleted": 0,
                "blocked": blocked,
                "results": results + blocked,
            }

    for row_id in ids:
        res = delete_row(table, row_id, confirm_cascade=confirm_cascade or table != "games")
        results.append(res)
        if res.get("needs_confirm"):
            blocked.append(res)
        elif res.get("ok"):
            deleted += 1

    return {
        "ok": len(blocked) == 0,
        "deleted": deleted,
        "blocked": blocked,
        "results": results,
    }


def truncate_table(table: str, *, confirm: bool = False) -> dict[str, Any]:
    _meta(table)
    if not confirm:
        raise HTTPException(status_code=400, detail="危险操作：请传 confirm=true 才会清空")
    conn = connect()
    try:
        count = int(conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"])
        conn.execute(f"DELETE FROM {table}")
        conn.commit()
        return {"ok": True, "table": table, "deleted": count}
    finally:
        conn.close()
