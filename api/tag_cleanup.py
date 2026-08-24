"""One-shot cleanup of platform/feature junk tags already stored in SQLite."""

from __future__ import annotations

import sqlite3
from typing import Any

from api.combos import is_junk_tag


def purge_junk_tags(conn: sqlite3.Connection) -> dict[str, Any]:
    """Delete rows in ``tags`` that match ``is_junk_tag``.

    Safe to run repeatedly. Does not invent or rewrite gameplay tags.
    """
    before = int(conn.execute("SELECT COUNT(*) AS c FROM tags").fetchone()["c"])
    distinct = conn.execute("SELECT DISTINCT tag FROM tags").fetchall()
    junk_names = sorted({str(r["tag"]) for r in distinct if is_junk_tag(str(r["tag"]))})
    deleted = 0
    by_tag: list[dict[str, Any]] = []
    for name in junk_names:
        n = int(
            conn.execute("SELECT COUNT(*) AS c FROM tags WHERE tag = ?", (name,)).fetchone()["c"]
        )
        if n <= 0:
            continue
        conn.execute("DELETE FROM tags WHERE tag = ?", (name,))
        deleted += n
        by_tag.append({"tag": name, "deleted": n})
    conn.commit()
    after = int(conn.execute("SELECT COUNT(*) AS c FROM tags").fetchone()["c"])
    by_tag.sort(key=lambda x: -int(x["deleted"]))
    return {
        "ok": True,
        "before": before,
        "after": after,
        "deleted": deleted,
        "distinct_junk": len(junk_names),
        "top_deleted": by_tag[:25],
        "message": (
            f"已清理 {deleted} 条垃圾标签（{len(junk_names)} 种），剩余 {after} 条"
            if deleted
            else "未发现需清理的垃圾标签"
        ),
    }
