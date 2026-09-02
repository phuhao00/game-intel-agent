"""市场地图 — 品类级供给/需求/质量聚合，面向投资人、开发者、策划三种角色。

原则：
- 仅使用真实爬取数据（games/tags/ratings/price_snapshots/news_items/rankings/player_stats）
- 批量查询 + 内存汇总，单次全量计算 O(游戏数 + 标签数×新闻数)，配合 api.cache 缓存
- 样本不足时如实标注，不夸大结论
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from api.combos import is_gameplay_tag
from api.invest import _confidence_level, _plain_tag

# 计算参与的候选品类上限（先按供给量取，再按机会分排序输出）
_CANDIDATE_TAGS = 40
_MIN_TAG_GAMES = 3

QUADRANTS = {
    "opportunity": {"label": "机会窗口", "hint": "需求信号强、供给还少 — 值得优先研究"},
    "red_sea": {"label": "主流红海", "hint": "需求大但竞品多 — 要么头部要么差异化"},
    "niche": {"label": "冷门待验证", "hint": "供需都低 — 低成本试错，别重仓"},
    "ebb": {"label": "退潮拥挤", "hint": "供给多但需求信号弱 — 谨慎进入"},
}

RISK_NOTES = [
    "样本来自公开商店/榜单爬取，存在平台与题材偏差，不代表全市场。",
    "需求指数由资讯提及、新品增速、榜单曝光、在线人数合成，是热度代理而非收入。",
    "评分口径因平台而异；样本 <5 款的品类结论仅供参考。",
    "本页帮助缩小研究范围，不构成投资建议。",
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _pctl_rank(sorted_vals: list[float], v: float) -> float:
    """Percentile rank (0-100) of v within sorted_vals."""
    if not sorted_vals:
        return 0.0
    below = 0
    for x in sorted_vals:
        if x < v:
            below += 1
        else:
            break
    # count equals for midpoint ranking
    equal = sum(1 for x in sorted_vals if x == v)
    return round(100.0 * (below + equal * 0.5) / len(sorted_vals), 1)


def _latest_per_game(
    conn: sqlite3.Connection, table: str, value_col: str
) -> dict[int, float]:
    """Latest value_col per game_id (SQLite bare-column MAX trick, single scan)."""
    rows = conn.execute(
        f"SELECT game_id, {value_col} AS v, MAX(captured_at) AS t FROM {table} GROUP BY game_id"
    ).fetchall()
    return {int(r["game_id"]): r["v"] for r in rows if r["v"] is not None}


def market_map(conn: sqlite3.Connection, limit: int = 24) -> dict[str, Any]:
    total_games = int(conn.execute("SELECT COUNT(*) AS c FROM games").fetchone()["c"])
    as_of = conn.execute("SELECT MAX(updated_at) AS t FROM games").fetchone()["t"]

    if total_games == 0:
        return {
            "as_of": as_of,
            "empty": True,
            "message": "库里还没有真实数据，请先点「立即更新」爬取，再看市场地图。",
            "sample": {"games": 0, "genres": 0},
            "genres": [],
            "quadrants": QUADRANTS,
            "roles": {},
            "risk_notes": RISK_NOTES,
        }

    # ---- 候选品类（过滤平台功能垃圾标签） ----
    tag_rows = conn.execute(
        """
        SELECT tag, COUNT(DISTINCT game_id) AS c
        FROM tags GROUP BY tag
        HAVING c >= ? ORDER BY c DESC LIMIT 200
        """,
        (_MIN_TAG_GAMES,),
    ).fetchall()
    candidates = [
        (str(r["tag"]), int(r["c"]))
        for r in tag_rows
        if is_gameplay_tag(str(r["tag"]))
    ][:_CANDIDATE_TAGS]

    if not candidates:
        return {
            "as_of": as_of,
            "empty": True,
            "message": "游戏已入库但玩法标签太少。优先爬 Steam / TapTap（带品类标签）后再看。",
            "sample": {"games": total_games, "genres": 0},
            "genres": [],
            "quadrants": QUADRANTS,
            "roles": {},
            "risk_notes": RISK_NOTES,
        }

    tag_names = [t for t, _ in candidates]
    ph = ",".join("?" for _ in tag_names)

    # ---- 批量取数（每表一次扫描） ----
    tag_games: dict[str, set[int]] = {t: set() for t in tag_names}
    for r in conn.execute(
        f"SELECT tag, game_id FROM tags WHERE tag IN ({ph})", tag_names
    ):
        tag_games[str(r["tag"])].add(int(r["game_id"]))

    game_meta: dict[int, dict[str, Any]] = {}
    for r in conn.execute(
        "SELECT id, title, platform, store_url, created_at FROM games"
    ):
        game_meta[int(r["id"])] = dict(r)

    latest_score = _latest_per_game(conn, "ratings", "score")
    latest_players = _latest_per_game(conn, "player_stats", "player_count")

    price_rows = conn.execute(
        "SELECT game_id, price AS p, is_free AS f, MAX(captured_at) AS t"
        " FROM price_snapshots GROUP BY game_id"
    ).fetchall()
    latest_price: dict[int, tuple[float | None, bool]] = {
        int(r["game_id"]): (r["p"], bool(r["f"])) for r in price_rows
    }

    since_30d = (_now() - timedelta(days=30)).isoformat()
    new_ids = {
        int(r["id"])
        for r in conn.execute(
            "SELECT id FROM games WHERE created_at >= ?", (since_30d,)
        )
    }

    since_14d = (_now() - timedelta(days=14)).isoformat()
    ranked_ids = {
        int(r["game_id"])
        for r in conn.execute(
            "SELECT DISTINCT game_id FROM rankings"
            " WHERE game_id IS NOT NULL AND captured_at >= ?",
            (since_14d,),
        )
    }

    news_texts = [
        (str(r["t"]) or "").lower()
        for r in conn.execute(
            "SELECT title || ' ' || COALESCE(summary, '') AS t FROM news_items"
            " WHERE captured_at >= ? ORDER BY captured_at DESC LIMIT 3000",
            (since_30d,),
        )
    ]

    # ---- 逐品类原始指标 ----
    raw: list[dict[str, Any]] = []
    for tag, _count in candidates:
        ids = tag_games[tag]
        n = len(ids)
        if n < _MIN_TAG_GAMES:
            continue
        scores = [latest_score[g] for g in ids if g in latest_score]
        prices = [
            latest_price[g][0]
            for g in ids
            if g in latest_price and latest_price[g][0] is not None and not latest_price[g][1]
        ]
        free_n = sum(1 for g in ids if g in latest_price and latest_price[g][1])
        players = sum(int(latest_players.get(g) or 0) for g in ids)
        tl = tag.lower()
        news_mentions = sum(1 for txt in news_texts if tl in txt)
        new_30d = len(ids & new_ids)
        ranking_hits = len(ids & ranked_ids)

        plat: dict[str, int] = {}
        for g in ids:
            p = game_meta.get(g, {}).get("platform")
            if p:
                plat[p] = plat.get(p, 0) + 1

        top = sorted(
            (g for g in ids if g in game_meta),
            key=lambda g: (latest_score.get(g) or 0, latest_players.get(g) or 0),
            reverse=True,
        )[:4]
        top_games = []
        for g in top:
            m = game_meta[g]
            price, free = latest_price.get(g, (None, False))
            top_games.append(
                {
                    "id": g,
                    "title": m["title"],
                    "platform": m["platform"],
                    "score": latest_score.get(g),
                    "price": price,
                    "is_free": 1 if free else 0,
                    "store_url": m["store_url"],
                }
            )

        raw.append(
            {
                "tag": tag,
                "game_count": n,
                "avg_score": round(sum(scores) / len(scores), 2) if scores else None,
                "rated_n": len(scores),
                "avg_price": round(sum(prices) / len(prices), 1) if prices else None,
                "free_share_pct": round(100 * free_n / n, 1) if n else 0,
                "players_online": players,
                "news_mentions": news_mentions,
                "new_30d": new_30d,
                "ranking_hits": ranking_hits,
                "platforms": plat,
                "top_games": top_games,
            }
        )

    # ---- 指数化（组内百分位，0-100） ----
    def sorted_of(key: str) -> list[float]:
        return sorted(float(r[key] or 0) for r in raw)

    s_supply = sorted_of("game_count")
    s_news = sorted_of("news_mentions")
    s_new = sorted_of("new_30d")
    s_rank = sorted_of("ranking_hits")
    s_players = sorted_of("players_online")

    signals_available = {
        "news": any(s_news),
        "rankings": any(s_rank),
        "players": any(s_players),
        "new_releases": any(s_new),
    }

    genres: list[dict[str, Any]] = []
    for r in raw:
        supply_idx = _pctl_rank(s_supply, float(r["game_count"]))
        demand_idx = round(
            0.35 * _pctl_rank(s_news, float(r["news_mentions"]))
            + 0.25 * _pctl_rank(s_new, float(r["new_30d"]))
            + 0.25 * _pctl_rank(s_rank, float(r["ranking_hits"]))
            + 0.15 * _pctl_rank(s_players, float(r["players_online"])),
            1,
        )
        avg_score = r["avg_score"]
        quality_idx = round(avg_score * 10, 1) if avg_score is not None else None
        # 质量系数：无评分按中性 0.88 处理，避免惩罚缺数据品类
        q_factor = 0.6 + 0.4 * (avg_score / 10) if avg_score is not None else 0.88
        opportunity = round(demand_idx * (100 - supply_idx) / 100 * q_factor, 1)

        hi_d, hi_s = demand_idx >= 50, supply_idx >= 50
        quadrant = (
            "opportunity" if hi_d and not hi_s
            else "red_sea" if hi_d and hi_s
            else "niche" if not hi_d and not hi_s
            else "ebb"
        )

        confidence = _confidence_level(r["game_count"])
        insufficient = r["game_count"] < 5
        if insufficient:
            verdict, reason = "样本偏少，谨慎参考", f"库内仅 {r['game_count']} 款同类"
        elif quadrant == "opportunity":
            verdict, reason = (
                "值得优先研究",
                f"需求指数 {demand_idx}，竞品 {r['game_count']} 款不算多",
            )
        elif quadrant == "red_sea":
            verdict, reason = (
                "差异化才有机会",
                f"竞品 {r['game_count']} 款，需求大但拥挤",
            )
        elif quadrant == "ebb":
            verdict, reason = (
                "谨慎进入",
                f"供给 {r['game_count']} 款不少，近期需求信号弱",
            )
        else:
            verdict, reason = "小成本验证", "供需都低，适合快速试错而非重仓"

        plain = _plain_tag(r["tag"])
        genres.append(
            {
                **r,
                "plain": plain["plain"],
                "subtitle": plain["subtitle"],
                "share_pct": round(100 * r["game_count"] / total_games, 1),
                "supply_index": supply_idx,
                "demand_index": demand_idx,
                "quality_index": quality_idx,
                "opportunity_score": opportunity,
                "quadrant": quadrant,
                "quadrant_label": QUADRANTS[quadrant]["label"],
                "verdict": verdict,
                "verdict_reason": reason,
                "confidence": confidence,
                "insufficient": insufficient,
            }
        )

    genres.sort(key=lambda g: g["opportunity_score"], reverse=True)
    genres = genres[: max(1, limit)]

    roles = _role_advice(genres)
    top_opp = [g for g in genres if g["quadrant"] == "opportunity" and not g["insufficient"]]
    red_sea = [g for g in genres if g["quadrant"] == "red_sea"]
    headline = _headline(top_opp, red_sea, total_games)

    return {
        "as_of": as_of,
        "empty": False,
        "message": None,
        "sample": {
            "games": total_games,
            "genres": len(genres),
            "news_30d": len(news_texts),
            "ranked_games_14d": len(ranked_ids),
        },
        "signals_available": signals_available,
        "headline": headline,
        "genres": genres,
        "quadrants": QUADRANTS,
        "roles": roles,
        "risk_notes": RISK_NOTES,
        "source": "SQLite 真实爬取聚合（Steam/Epic/TapTap/GOG/Xbox/PSN/itch）",
    }


def _headline(
    top_opp: list[dict[str, Any]], red_sea: list[dict[str, Any]], total: int
) -> str:
    if top_opp:
        names = "、".join(f"「{g['plain']}」" for g in top_opp[:2])
        return f"基于 {total} 款真实游戏：当前最像机会窗口的是 {names}；红海品类共 {len(red_sea)} 个，进入需差异化。"
    if red_sea:
        return f"基于 {total} 款真实游戏：暂未发现明显机会窗口，主流品类竞争激烈，建议在细分组合里找空白（见类型实验室）。"
    return f"基于 {total} 款真实游戏：需求信号仍偏弱，多爬几轮数据后结论会更可靠。"


def _role_advice(genres: list[dict[str, Any]]) -> dict[str, Any]:
    """按角色生成'你现在可以做什么'——全部由真实聚合驱动。"""
    solid = [g for g in genres if not g["insufficient"]]
    opp = [g for g in solid if g["quadrant"] == "opportunity"]
    red = [g for g in solid if g["quadrant"] == "red_sea"]
    # 口碑洼地：需求不低但平均分 <7.5 → 体验升级空间
    weak_quality = [
        g for g in solid
        if g["demand_index"] >= 40 and g["avg_score"] is not None and g["avg_score"] < 7.5
    ]
    niche = [g for g in solid if g["quadrant"] == "niche"]

    def brief(g: dict[str, Any]) -> str:
        return (
            f"「{g['plain']}」（{g['subtitle']}）：机会分 {g['opportunity_score']}，"
            f"竞品 {g['game_count']} 款，需求指数 {g['demand_index']}"
            + (f"，均分 {g['avg_score']}" if g["avg_score"] is not None else "")
        )

    investor_actions = [f"优先尽调 {brief(g)}" for g in opp[:3]] or [
        "暂无高置信机会窗口——先看「类型实验室」的稀缺组合，或多爬几轮数据"
    ]
    if red:
        investor_actions.append(
            f"红海警示：{'、'.join('「' + g['plain'] + '」' for g in red[:3])} 竞品密集，只投有明确差异化的团队"
        )

    dev_targets = [g for g in opp if g["game_count"] <= 25][:3] or opp[:2]
    developer_actions = [
        f"可立项方向 {brief(g)} — 点开看代表作找差异化切口" for g in dev_targets
    ] or ["机会窗口暂缺——去「类型实验室」组合 2~3 个标签找空白点"]
    if niche:
        developer_actions.append(
            f"低成本试错备选：{'、'.join('「' + g['plain'] + '」' for g in niche[:2])}（供需都低，适合 Game Jam 级验证）"
        )

    planner_actions = [
        f"体验升级空间：「{g['plain']}」玩家在玩但均分仅 {g['avg_score']} — 研究差评点做爽点设计"
        for g in weak_quality[:3]
    ] or ["暂无明显口碑洼地——关注机会窗口品类的代表作长短板"]
    if red:
        g = red[0]
        planner_actions.append(
            f"红海参考：「{g['plain']}」头部玩法已验证，可借鉴其核心循环嫁接到机会品类"
        )

    return {
        "investor": {
            "title": "投资人 · 该看哪些赛道",
            "actions": investor_actions,
        },
        "developer": {
            "title": "开发者 · 该做什么游戏",
            "actions": developer_actions,
        },
        "planner": {
            "title": "策划 · 该抄什么作业",
            "actions": planner_actions,
        },
    }
