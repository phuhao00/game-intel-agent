"""YC / early-investor dashboard — real SQLite aggregates only (no fake seed)."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from typing import Any

from api.platforms import PLATFORM_LABELS, PLATFORMS

# Reuse combo heuristics for Market / blank-space signals
from api import combos as combo_svc


def _row(r: sqlite3.Row | None) -> dict[str, Any]:
    return dict(r) if r is not None else {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# Price histogram bins (CNY)
PRICE_BINS = [
    (0, 0, "免费"),
    (0.01, 30, "¥1–30"),
    (30, 68, "¥30–68"),
    (68, 128, "¥68–128"),
    (128, 198, "¥128–198"),
    (198, 298, "¥198–298"),
    (298, 1e9, "¥298+"),
]

# Score histogram bins (0–10 scale; Steam review_score may be 1–10)
SCORE_BINS = [
    (0, 5, "<5"),
    (5, 6, "5–6"),
    (6, 7, "6–7"),
    (7, 8, "7–8"),
    (8, 9, "8–9"),
    (9, 10.01, "9–10"),
]

YC_RISK_NOTES = [
    "数据来自公开商店/榜单爬取，存在样本偏差，不可外推为全市场。",
    "商店评分口径因平台而异，不可直接横向比较。",
    "榜单名次、在线人数仅为热度参考，不等于收入或留存。",
    "样本不足时会标注；本页仅供方向参考，不是投资建议。",
]

# 标签 → (白话玩法描述, 英文/专业副标题)
TAG_PLAIN: dict[str, tuple[str, str]] = {
    "Roguelike": ("像《哈迪斯》那样一轮轮打", "Roguelike"),
    "Co-op": ("可以跟朋友一起玩", "Co-op"),
    "Deck-building": ("边打边组牌组", "Deck-building"),
    "Card": ("卡牌玩法", "Card"),
    "RPG": ("角色成长、打怪升级", "RPG"),
    "ARPG": ("动作+角色成长", "ARPG"),
    "FPS": ("第一人称射击", "FPS"),
    "射击": ("枪战射击", "射击"),
    "开放世界": ("大地图自由探索", "开放世界"),
    "Survival": ("搜集资源活下去", "Survival"),
    "恐怖": ("吓人、悬疑氛围", "恐怖"),
    "Strategy": ("动脑布局、排兵布阵", "Strategy"),
    "Puzzle": ("解谜动脑", "Puzzle"),
    "Metroidvania": ("类银河恶魔城、地图探索", "Metroidvania"),
    "Extraction": ("搜刮撤离、高风险高回报", "Extraction"),
    "大逃杀": ("百人厮杀、活到最后", "大逃杀"),
    "Tower Defense": ("塔防守家", "Tower Defense"),
    "Multiplayer": ("多人对战/合作", "Multiplayer"),
    "Singleplayer": ("单人体验", "Singleplayer"),
    "Indie": ("独立小团队作品", "Indie"),
    "Narrative": ("剧情驱动、讲故事", "Narrative"),
    "Adventure": ("冒险探索", "Adventure"),
    "Action": ("动作打斗", "Action"),
    "魂like": ("像《黑魂》那样高难度", "魂like"),
    "二次元": ("动漫画风", "二次元"),
    "MMO": ("大型多人在线", "MMO"),
    "Simulation": ("模拟经营/生活", "Simulation"),
    "Tactical": ("战术配合", "Tactical"),
    "Competitive": ("竞技对抗", "Competitive"),
}

VERDICT_TRY = "值得小团队试"
VERDICT_CROWDED = "已拥挤，谨慎"
VERDICT_INSUFFICIENT = "样本偏少，谨慎参考"
VERDICT_WATCH = "先观察，别急着投"


def _confidence_level(n: int) -> str:
    if n >= 10:
        return "high"
    if n >= 5:
        return "medium"
    return "low"


def _competition_level(n: int) -> tuple[str, str]:
    """Return (白话竞争等级, color token)."""
    if n <= 3:
        return "蓝海", "green"
    if n <= 10:
        return "竞争适中", "yellow"
    return "红海拥挤", "red"


def _plain_tag(tag: str) -> dict[str, str]:
    if tag in TAG_PLAIN:
        plain, sub = TAG_PLAIN[tag]
        return {"plain": plain, "subtitle": sub}
    return {"plain": f"带「{tag}」标签的玩法", "subtitle": tag}


def _plain_combo(tags: list[str]) -> dict[str, str]:
    if len(tags) >= 2:
        a, b = _plain_tag(tags[0]), _plain_tag(tags[1])
        return {
            "plain": f"{a['plain']}，还能{b['plain'].replace('可以', '')}",
            "subtitle": " + ".join(tags[:2]),
        }
    if tags:
        t = _plain_tag(tags[0])
        return {"plain": t["plain"], "subtitle": tags[0]}
    return {"plain": "未知赛道", "subtitle": ""}


def _invest_verdict(
    combo_count: int,
    avg_score: float | None,
    signal: str,
) -> tuple[str, str]:
    if combo_count < 5:
        return VERDICT_INSUFFICIENT, "库里同类型游戏少于 5 款，结论仅供参考"
    if signal == "空白机会" and (avg_score is None or avg_score >= 7.5):
        return VERDICT_TRY, "需求在、竞品少，小团队有机会做差异化"
    # Only call crowded when co-occurrence is truly dense
    if combo_count >= 18 or (signal == "过热赛道" and combo_count >= 14):
        return VERDICT_CROWDED, f"库里已有 {combo_count} 款同类，要做出头很难"
    if signal == "冷门空白":
        return VERDICT_WATCH, "玩家需求可能不大，先验证再投入"
    if avg_score is not None and avg_score >= 8.0 and combo_count <= 8:
        return VERDICT_TRY, "口碑好、竞争不算挤，值得深入研究"
    return VERDICT_WATCH, "信号混合，建议多看几款代表作再决定"


def invest_dashboard(conn: sqlite3.Connection) -> dict[str, Any]:
    """Aggregate YC-oriented insight charts from crawled SQLite data."""
    game_count = conn.execute("SELECT COUNT(*) AS c FROM games").fetchone()["c"]
    tag_count = conn.execute("SELECT COUNT(*) AS c FROM tags").fetchone()["c"]
    rating_count = conn.execute(
        "SELECT COUNT(DISTINCT game_id) AS c FROM ratings WHERE score IS NOT NULL"
    ).fetchone()["c"]
    price_count = conn.execute("SELECT COUNT(*) AS c FROM price_snapshots").fetchone()["c"]
    news_count = conn.execute("SELECT COUNT(*) AS c FROM news_items").fetchone()["c"]
    ranking_count = conn.execute("SELECT COUNT(*) AS c FROM rankings").fetchone()["c"]

    latest_game = conn.execute("SELECT MAX(updated_at) AS t FROM games").fetchone()["t"]
    latest_price = conn.execute("SELECT MAX(captured_at) AS t FROM price_snapshots").fetchone()["t"]
    latest_rank = conn.execute("SELECT MAX(captured_at) AS t FROM rankings").fetchone()["t"]

    platforms = []
    for platform in PLATFORMS:
        gc = conn.execute(
            "SELECT COUNT(*) AS c FROM games WHERE platform=?", (platform,)
        ).fetchone()["c"]
        nc = conn.execute(
            "SELECT COUNT(*) AS c FROM news_items WHERE platform=?", (platform,)
        ).fetchone()["c"]
        rc = conn.execute(
            "SELECT COUNT(*) AS c FROM rankings WHERE platform=?", (platform,)
        ).fetchone()["c"]
        avg_score = conn.execute(
            """
            SELECT ROUND(AVG(r.score), 2) AS avg_score
            FROM games g
            JOIN ratings r ON r.id = (
                SELECT id FROM ratings WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE g.platform=? AND r.score IS NOT NULL
            """,
            (platform,),
        ).fetchone()["avg_score"]
        avg_price = conn.execute(
            """
            SELECT ROUND(AVG(ps.price), 1) AS avg_price
            FROM games g
            JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE g.platform=? AND ps.is_free=0 AND ps.price IS NOT NULL
            """,
            (platform,),
        ).fetchone()["avg_price"]
        platforms.append(
            {
                "platform": platform,
                "label": PLATFORM_LABELS[platform],
                "game_count": gc,
                "news_count": nc,
                "ranking_count": rc,
                "avg_score": avg_score,
                "avg_price": avg_price,
            }
        )

    # Latest price per game for histograms / scatter
    latest_prices = [
        _row(r)
        for r in conn.execute(
            """
            SELECT g.id, g.title, g.platform, ps.price, ps.discount_pct, ps.is_free,
                   r.score
            FROM games g
            JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            LEFT JOIN ratings r ON r.id = (
                SELECT id FROM ratings WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            """
        )
    ]

    price_hist = []
    for lo, hi, label in PRICE_BINS:
        if label == "免费":
            n = sum(1 for p in latest_prices if p.get("is_free"))
        else:
            n = sum(
                1
                for p in latest_prices
                if not p.get("is_free")
                and p.get("price") is not None
                and lo <= float(p["price"]) < hi
            )
        price_hist.append({"bin": label, "count": n})

    discount_hist = [
        {"bin": "无折扣", "count": 0},
        {"bin": "1–20%", "count": 0},
        {"bin": "21–40%", "count": 0},
        {"bin": "41–60%", "count": 0},
        {"bin": "61%+", "count": 0},
    ]
    for p in latest_prices:
        if p.get("is_free"):
            continue
        d = int(p.get("discount_pct") or 0)
        if d <= 0:
            discount_hist[0]["count"] += 1
        elif d <= 20:
            discount_hist[1]["count"] += 1
        elif d <= 40:
            discount_hist[2]["count"] += 1
        elif d <= 60:
            discount_hist[3]["count"] += 1
        else:
            discount_hist[4]["count"] += 1

    score_hist = []
    scored = [p for p in latest_prices if p.get("score") is not None]
    for lo, hi, label in SCORE_BINS:
        n = sum(1 for p in scored if lo <= float(p["score"]) < hi)
        score_hist.append({"bin": label, "count": n})

    scatter = [
        {
            "id": p["id"],
            "title": p["title"],
            "platform": p["platform"],
            "price": float(p["price"]),
            "score": float(p["score"]),
        }
        for p in latest_prices
        if not p.get("is_free")
        and p.get("price") is not None
        and p.get("score") is not None
        and float(p["price"]) > 0
    ]
    value_picks = sorted(
        [s for s in scatter if s["score"] >= 8 and s["price"] <= 68],
        key=lambda x: (-x["score"], x["price"]),
    )[:12]

    price_trend = [
        _row(r)
        for r in conn.execute(
            """
            SELECT date(captured_at) AS day,
                   ROUND(AVG(price), 1) AS avg_price,
                   COUNT(*) AS n
            FROM price_snapshots
            WHERE is_free = 0 AND price IS NOT NULL AND price > 0
            GROUP BY date(captured_at)
            ORDER BY day ASC
            LIMIT 90
            """
        )
    ]

    epic_free = [
        _row(r)
        for r in conn.execute(
            """
            SELECT g.id, g.title, g.store_url, g.platform, ps.price, ps.original_price,
                   ps.discount_pct, ps.captured_at
            FROM games g
            JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE g.platform = 'epic' AND ps.is_free = 1
            ORDER BY ps.captured_at DESC
            LIMIT 30
            """
        )
    ]

    taptap_rankings = _taptap_rank_moves(conn, category="hot", limit=20)

    # --- YC-oriented blocks (real crawl only) ---
    opp = combo_svc.opportunities(conn, limit=16, min_single=2, mode="tracks")
    combos = combo_svc.list_combos(conn, min_count=1, limit=12)
    opportunity_matrix = _opportunity_matrix(opp.get("opportunities") or [])
    competition = _competition_density(conn, combos.get("combos") or [])
    track_cards = _track_cards(opp.get("opportunities") or [], competition)
    why_now = _why_now_timeline(conn, epic_free, taptap_rankings, latest_prices)
    traction = _traction_proxies(conn, taptap_rankings)

    min_for_charts = 5
    sufficiency = {
        "games": game_count >= min_for_charts,
        "prices": len(latest_prices) >= min_for_charts,
        "scores": len(scored) >= min_for_charts,
        "scatter": len(scatter) >= 3,
        "price_trend": len(price_trend) >= 2,
        "tags": tag_count >= 10,
        "opportunities": not bool(opp.get("insufficient")),
        "competition": len(competition) >= 2,
        "why_now": len(why_now.get("events") or []) >= 2,
        "traction": bool(traction.get("items")),
    }

    return {
        "as_of": _now_iso(),
        "source": "SQLite crawl (Steam / Epic / TapTap / …)",
        "audience": "YC / 早期创业投资人",
        "subtitle": "判断品类机会、市场空白、可投资玩法赛道与时间窗口信号 — 非财务审计看板",
        "sample": {
            "games": game_count,
            "tags": tag_count,
            "games_with_rating": rating_count,
            "price_snapshots": price_count,
            "news": news_count,
            "rankings": ranking_count,
            "latest_game_at": latest_game,
            "latest_price_at": latest_price,
            "latest_ranking_at": latest_rank,
        },
        "sufficiency": sufficiency,
        "platforms": platforms,
        "price_histogram": price_hist,
        "discount_histogram": discount_hist,
        "score_histogram": score_hist,
        "score_price_scatter": scatter[:200],
        "value_picks": value_picks,
        "price_trend": price_trend,
        "epic_free": epic_free,
        "taptap_rankings": taptap_rankings,
        # YC modules
        "opportunity_matrix": opportunity_matrix,
        "competition": competition,
        "why_now": why_now,
        "traction": traction,
        "track_cards": track_cards,
        "opportunity_meta": {
            "note": opp.get("note"),
            "confidence": opp.get("confidence"),
            "insufficient": opp.get("insufficient"),
            "llm": opp.get("llm"),
            "sample_n": (opp.get("meta") or {}).get("sample_n"),
        },
        "risk_notes": YC_RISK_NOTES,
        "empty": game_count == 0,
        "message": (
            None
            if game_count > 0
            else "暂无真实数据，请先在侧栏点击「立即更新」爬取 Steam / Epic / TapTap"
        ),
    }


def invest_thesis(
    conn: sqlite3.Connection,
    *,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """One-click category investment thesis from real stats (+ optional LLM)."""
    game_count = conn.execute("SELECT COUNT(*) AS c FROM games").fetchone()["c"]
    if game_count == 0:
        return {
            "empty": True,
            "message": "暂无真实数据，请先爬取后再生成 thesis",
            "thesis": None,
            "mode": "none",
        }

    focus_tags = [t.strip() for t in (tags or []) if t and t.strip()]
    opp = combo_svc.opportunities(conn, limit=8, min_single=2, mode="tracks")
    top = opp.get("opportunities") or []

    pick = None
    if focus_tags and len(focus_tags) >= 2:
        wanted = {combo_svc.normalize_tag(t) for t in focus_tags}
        for item in top:
            if set(item.get("tags") or []) == wanted or wanted.issubset(set(item.get("tags") or [])):
                pick = item
                break
        if pick is None:
            # fall back to combo query stats
            q = combo_svc.query_combo(conn, focus_tags)
            pick = {
                "tags": focus_tags[:2],
                "label": " + ".join(focus_tags[:2]),
                "count": q.get("count") or 0,
                "tag_a_count": None,
                "tag_b_count": None,
                "expected": None,
                "potential_score": None,
                "avg_score": q.get("avg_score"),
                "platforms": q.get("platforms") or {},
                "games": (q.get("games") or [])[:5],
                "rationale": q.get("note") or "基于指定标签的库内共现统计。",
            }
    if pick is None and top:
        pick = top[0]

    if pick is None:
        return {
            "empty": False,
            "message": "标签共现样本不足，无法生成品类 thesis — 请先充实爬取数据",
            "thesis": None,
            "mode": "insufficient",
            "stats": {"sample_games": game_count},
        }

    why = _why_now_timeline(conn, [], _taptap_rank_moves(conn), [])
    traction = _traction_proxies(conn, _taptap_rank_moves(conn))
    template = _thesis_template(pick, why, traction, opp.get("confidence"))

    mode = "template"
    body = template
    llm_status = "skipped"
    if os.environ.get("OPENAI_API_KEY"):
        polished = _try_llm_thesis(pick, template)
        llm_status = polished.get("status", "unavailable")
        if polished.get("text"):
            body = polished["text"]
            mode = "llm"

    return {
        "empty": False,
        "message": None,
        "mode": mode,
        "llm": llm_status,
        "focus": pick.get("label"),
        "stats": {
            "label": pick.get("label"),
            "tags": pick.get("tags"),
            "combo_count": pick.get("count"),
            "tag_a_count": pick.get("tag_a_count"),
            "tag_b_count": pick.get("tag_b_count"),
            "expected": pick.get("expected"),
            "potential_score": pick.get("potential_score"),
            "avg_score": pick.get("avg_score"),
            "platforms": pick.get("platforms"),
            "confidence": opp.get("confidence"),
            "sample_n": (opp.get("meta") or {}).get("sample_n"),
            "representative_games": [
                {"title": g.get("title"), "platform": g.get("platform"), "score": g.get("score")}
                for g in (pick.get("games") or [])[:5]
            ],
        },
        "thesis": body,
        "disclaimer": "基于公开爬取样本的启发式短文，非投资建议；无 OPENAI_API_KEY 时使用模板。",
    }


def invest_summary(conn: sqlite3.Connection) -> dict[str, Any]:
    """Plain-language YC summary: hero conclusions + track list."""
    game_count = conn.execute("SELECT COUNT(*) AS c FROM games").fetchone()["c"]
    if game_count == 0:
        return {
            "empty": True,
            "message": "暂无真实数据，请先在侧栏点击「立即更新」爬取 Steam / Epic / TapTap",
            "as_of": _now_iso(),
            "last_crawl_at": None,
            "guidance": {
                "level": "empty",
                "title": "库是空的",
                "hint": "点「立即更新」拉取真实商店数据；不要指望演示造数。",
                "actions": ["crawl"],
            },
            "hero_cards": [],
            "tracks": [],
            "why_now_summary": None,
            "sample": {"games": 0},
            "risk_notes": YC_RISK_NOTES,
        }

    opp = combo_svc.opportunities(conn, limit=20, min_single=2, mode="tracks")
    combos = combo_svc.list_combos(conn, min_count=1, limit=16)
    competition = _competition_density(conn, combos.get("combos") or [])
    dens_map = {c["label"]: c for c in competition}
    epic_free = [
        _row(r)
        for r in conn.execute(
            """
            SELECT g.id, g.title, ps.captured_at
            FROM games g
            JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE g.platform = 'epic' AND ps.is_free = 1
            ORDER BY ps.captured_at DESC LIMIT 10
            """
        )
    ]
    taptap = _taptap_rank_moves(conn)
    why = _why_now_timeline(conn, epic_free, taptap, [])

    tracks = _build_tracks(opp.get("opportunities") or [], dens_map, conn)
    hero_cards = _build_hero_cards(conn, tracks, opp, why, epic_free, taptap)
    why_summary = _why_now_plain(why, taptap)

    rating_count = conn.execute(
        "SELECT COUNT(DISTINCT game_id) AS c FROM ratings WHERE score IS NOT NULL"
    ).fetchone()["c"]

    last_crawl_at = None
    try:
        from api.crawl_service import crawl_service

        st = crawl_service.get_status()
        last_crawl_at = st.get("last_success_at") or (st.get("last_job") or {}).get("finished_at")
    except Exception:
        last_crawl_at = None

    # Guidance when library is thin for YC scanning
    guidance = None
    if game_count < 40 or len(tracks) < 3:
        guidance = {
            "level": "thin",
            "title": "样本偏少，结论仅供扫一眼",
            "hint": "建议侧栏点「立即更新」多爬 Steam / Epic / TapTap；有玩法标签后赛道会更稳。",
            "actions": ["crawl", "combos", "rankings"],
        }
    elif any(t.get("insufficient") for t in tracks[:6]):
        guidance = {
            "level": "partial",
            "title": "部分赛道样本不足",
            "hint": "点开赛道看代表作；不足的赛道请先扩充爬取，勿过度解读。",
            "actions": ["crawl", "catalog"],
        }

    return {
        "empty": False,
        "message": None,
        "as_of": _now_iso(),
        "last_crawl_at": last_crawl_at,
        "source": "SQLite 爬虫（Steam / Epic / TapTap 等）",
        "meaning": "下面每块都先给结论，再展示数据；数字全部来自真实爬取，样本少会标注。",
        "guidance": guidance,
        "sample": {
            "games": game_count,
            "games_with_rating": rating_count,
            "tracks": len(tracks),
        },
        "hero_cards": hero_cards,
        "tracks": tracks,
        "why_now_summary": why_summary,
        "risk_notes": YC_RISK_NOTES,
    }


def invest_picks(
    conn: sqlite3.Connection,
    *,
    sort: str = "opportunity",
    limit: int = 24,
) -> dict[str, Any]:
    """Curated game list with plain-language reasons."""
    game_count = conn.execute("SELECT COUNT(*) AS c FROM games").fetchone()["c"]
    if game_count == 0:
        return {
            "empty": True,
            "message": "暂无真实数据，请先爬取",
            "items": [],
            "sort": sort,
        }

    limit = max(1, min(limit, 60))
    items: list[dict[str, Any]] = []

    if sort in ("opportunity", "high_score_low_competition", "all"):
        items.extend(_picks_high_score_low_competition(conn, limit))

    if sort in ("new", "all"):
        for p in _picks_new_games(conn, limit):
            if not any(x["id"] == p["id"] for x in items):
                items.append(p)

    if sort in ("cross_platform", "all"):
        for p in _picks_cross_platform(conn, limit):
            if not any(x["id"] == p["id"] for x in items):
                items.append(p)

    if sort == "opportunity":
        items.sort(key=lambda x: (-(x.get("score") or 0), x.get("competition_count") or 99))
    elif sort == "new":
        items.sort(key=lambda x: x.get("created_at") or "", reverse=True)

    return {
        "empty": False,
        "message": None if items else "样本不足，请多爬几次后再看",
        "sort": sort,
        "filters": [
            {"id": "opportunity", "label": "高口碑低竞争"},
            {"id": "new", "label": "近期入库新品"},
            {"id": "cross_platform", "label": "多平台出现"},
            {"id": "all", "label": "全部"},
        ],
        "items": items[:limit],
        "as_of": _now_iso(),
    }


def _build_tracks(
    opportunities: list[dict[str, Any]],
    dens_map: dict[str, dict[str, Any]],
    conn: sqlite3.Connection,
) -> list[dict[str, Any]]:
    if not opportunities:
        return []

    max_heat = max((float(it.get("count") or 0) for it in opportunities), default=1.0) or 1.0
    tracks: list[dict[str, Any]] = []

    for it in opportunities[:16]:
        tags = it.get("tags") or []
        label = it.get("label") or ""
        plain = _plain_combo(tags)
        co = int(it.get("count") or 0)
        dens = dens_map.get(label)
        comp_label, comp_color = _competition_level(co)
        ca = float(it.get("tag_a_count") or 0)
        cb = float(it.get("tag_b_count") or 0)
        demand = (ca + cb) / 2
        scarcity = max(0.0, 1.0 - co / max(float(it.get("expected") or 0.5), 0.5))
        signal = _quadrant(demand, scarcity, float(co))
        avg = it.get("avg_score")
        verdict, verdict_reason = _invest_verdict(co, avg, signal)
        new_30d = _new_games_for_tags(conn, tags, days=30)
        news_n = _news_mentions_for_tags(conn, tags)
        # Heat bar = real co-occurrence share (never all-zero when library has pairs)
        heat_pct = round(min(100, (co / max(max_heat, 1)) * 100))

        price_bands = dens.get("price_bands") if dens else _price_bands_for_combo(conn, tags)
        has_price = any(int(b.get("count") or 0) > 0 for b in (price_bands or []))

        tracks.append(
            {
                "label": label,
                "tags": tags,
                "plain_name": plain["plain"],
                "subtitle": plain["subtitle"],
                "meaning": f"这个赛道{'玩家口碑不错' if avg and avg >= 8 else '还在验证口碑' if avg else '口碑数据少'}，"
                f"{'竞争不算挤' if comp_color == 'green' else '竞争适中' if comp_color == 'yellow' else '已经很挤了'}。",
                "heat": {
                    "game_count": co,
                    "related_tags_total": int(ca + cb),
                    "new_30d": new_30d,
                    "news_mentions": news_n,
                    "bar_pct": heat_pct,
                },
                "competition": {
                    "level": comp_label,
                    "color": comp_color,
                    "game_count": co,
                },
                "avg_score": avg,
                "price_bands": price_bands,
                "verdict": verdict,
                "verdict_reason": verdict_reason,
                "signal": signal,
                "sample_count": co,
                "confidence": _confidence_level(co),
                "insufficient": co < 5,
                "games": (it.get("games") or [])[:8],
                # Prefer scored+priced tracks; sweet-spot sample (5–15) over mega-crowded
                "_rank_score": (
                    (3 if avg is not None else 0)
                    + (2 if has_price else 0)
                    + (2 if 5 <= co <= 15 else (1 if 3 <= co < 5 else 0))
                    + (float(avg) / 10.0 if avg is not None else 0.0)
                    - (0.5 if co >= 20 else 0.0)
                ),
            }
        )

    tracks.sort(
        key=lambda t: (
            -float(t.get("_rank_score") or 0),
            # among equals, prefer fewer competitors (less crowded)
            int(t.get("sample_count") or 0),
            t.get("label") or "",
        )
    )
    for t in tracks:
        t.pop("_rank_score", None)

    # Diversify: mix lower-competition / mid / high-heat tracks for YC scanning
    if len(tracks) > 6:
        low = [t for t in tracks if int(t.get("sample_count") or 0) < 10]
        mid = [t for t in tracks if 10 <= int(t.get("sample_count") or 0) < 18]
        high = [t for t in tracks if int(t.get("sample_count") or 0) >= 18]
        mixed: list[dict[str, Any]] = []
        for bucket in (mid, low, high):
            for t in bucket:
                if t not in mixed:
                    mixed.append(t)
                if len(mixed) >= 12:
                    break
            if len(mixed) >= 12:
                break
        if len(mixed) >= 6:
            tracks = mixed[:12]
        else:
            tracks = tracks[:12]
    else:
        tracks = tracks[:12]
    return tracks


def _build_hero_cards(
    conn: sqlite3.Connection,
    tracks: list[dict[str, Any]],
    opp: dict[str, Any],
    why: dict[str, Any],
    epic_free: list[dict[str, Any]],
    taptap: dict[str, Any],
) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []

    # 1. 正在变热
    hot_track = None
    for t in tracks:
        if t.get("new_30d", 0) > 0 or t["heat"]["bar_pct"] >= 60:
            hot_track = t
            break
    if hot_track is None and tracks:
        hot_track = max(tracks, key=lambda x: x["heat"]["bar_pct"])
    if hot_track:
        n_new = hot_track["heat"]["new_30d"]
        avg = hot_track.get("avg_score")
        avg_txt = f"，均分 {avg}" if avg is not None else ""
        cards.append(
            {
                "icon": "🔥",
                "title": "正在变热的玩法",
                "summary": (
                    f"{hot_track['subtitle']}：库内 {hot_track['heat']['game_count']} 款"
                    f"{f'，近 30 天新增 {n_new} 款' if n_new else ''}{avg_txt}"
                ),
                "meaning": "开发者正在往这个方向做，玩家也在关注",
                "confidence": hot_track["confidence"],
                "sample_count": hot_track["sample_count"],
            }
        )

    # 2. 空白机会
    blank = next((t for t in tracks if t.get("signal") == "空白机会"), None)
    if blank is None:
        blank = min(tracks, key=lambda x: x["heat"]["game_count"], default=None) if tracks else None
    if blank:
        cards.append(
            {
                "icon": "🕳️",
                "title": "还没人扎堆的方向",
                "summary": f"{blank['subtitle']} 组合库里仅 {blank['heat']['game_count']} 款",
                "meaning": "热门标签碰在一起但作品少，可能有差异化空间",
                "confidence": blank["confidence"],
                "sample_count": blank["sample_count"],
            }
        )

    # 2b. 三元玩法空白（3-tag 共现稀缺）
    multi_opp = combo_svc.multi_opportunities(conn, size=3, limit=5)
    top_multi = next(
        (
            o
            for o in (multi_opp.get("opportunities") or [])
            if 0 <= int(o.get("count", 0)) <= 6
        ),
        None,
    )
    if top_multi:
        cards.append(
            {
                "icon": "🧩",
                "title": "三元玩法空白",
                "summary": (
                    f"{top_multi['label']} 仅 {top_multi['count']} 款共现"
                    f"（潜力 {top_multi.get('potential_score', '—')}）"
                ),
                "meaning": "三个热门标签同时出现但作品稀少，可能有交叉创新空间",
                "confidence": "low" if top_multi.get("insufficient") else "medium",
                "sample_count": int(top_multi.get("count") or 0),
            }
        )

    # 3. 玩家愿意付钱
    premium = conn.execute(
        """
        SELECT COUNT(*) AS c
        FROM games g
        JOIN price_snapshots ps ON ps.id = (
            SELECT id FROM price_snapshots WHERE game_id=g.id
            ORDER BY captured_at DESC LIMIT 1
        )
        JOIN ratings r ON r.id = (
            SELECT id FROM ratings WHERE game_id=g.id
            ORDER BY captured_at DESC LIMIT 1
        )
        WHERE ps.is_free=0 AND ps.price > 140 AND r.score >= 8.5
        """
    ).fetchone()["c"]
    cards.append(
        {
            "icon": "💰",
            "title": "玩家愿意付钱",
            "summary": f"高口碑（≥8.5 分）且定价 ¥140+ 的有 {premium} 款",
            "meaning": "说明这类玩家不只看免费，愿意为品质掏钱",
            "confidence": _confidence_level(premium),
            "sample_count": premium,
        }
    )

    # 4. 时间窗口
    rising = [r for r in (taptap.get("items") or []) if (r.get("rank_delta") or 0) > 0 or r.get("is_new")]
    deep_discount = conn.execute(
        """
        SELECT COUNT(*) AS c FROM games g
        JOIN price_snapshots ps ON ps.id = (
            SELECT id FROM price_snapshots WHERE game_id=g.id
            ORDER BY captured_at DESC LIMIT 1
        )
        WHERE ps.is_free=0 AND ps.discount_pct >= 40
        """
    ).fetchone()["c"]
    window_parts = []
    if len(epic_free) > 0:
        window_parts.append(f"Epic 限免 {len(epic_free)} 款")
    if deep_discount:
        window_parts.append(f"深折扣 {deep_discount} 款")
    if rising:
        window_parts.append(f"TapTap 排名上升 {len(rising)} 款")
    news_recent = sum(d.get("n", 0) for d in (why.get("news_by_day") or [])[-7:])
    if news_recent:
        window_parts.append(f"近 7 天资讯 {news_recent} 条")

    cards.append(
        {
            "icon": "⏰",
            "title": "为什么现在值得看",
            "summary": " · ".join(window_parts) if window_parts else "信号还少，多点几次「立即更新」",
            "meaning": "限免、打折、榜单变动说明市场正在活跃",
            "confidence": "medium" if window_parts else "low",
            "sample_count": len(window_parts),
        }
    )

    return cards[:5]


def _why_now_plain(why: dict[str, Any], taptap: dict[str, Any]) -> dict[str, Any]:
    events = why.get("events") or []
    timeline: list[dict[str, Any]] = []
    kind_icons = {
        "限免": "🎁",
        "折扣潮": "🏷️",
        "排行变动": "📈",
        "资讯热度": "📰",
    }
    for e in events[:12]:
        kind = e.get("kind") or ""
        timeline.append(
            {
                "day": e.get("day"),
                "icon": kind_icons.get(kind, "📌"),
                "label": kind,
                "title": e.get("title"),
                "detail": e.get("detail"),
            }
        )
    return {
        "meaning": "市场在动的时候，新游戏更容易被看见；多爬几次对比更准确",
        "timeline": timeline,
        "taptap_note": taptap.get("note"),
        "news_by_day": why.get("news_by_day") or [],
    }


def _new_games_for_tags(conn: sqlite3.Connection, tags: list[str], *, days: int = 30) -> int:
    if not tags:
        return 0
    game_tags = combo_svc._game_tag_sets(conn)
    needed = {combo_svc.normalize_tag(t) for t in tags}
    gids = [gid for gid, ts in game_tags.items() if needed.issubset(ts)]
    if not gids:
        return 0
    placeholders = ",".join("?" * len(gids))
    row = conn.execute(
        f"""
        SELECT COUNT(*) AS c FROM games
        WHERE id IN ({placeholders})
          AND datetime(created_at) >= datetime('now', ?)
        """,
        (*gids, f"-{days} days"),
    ).fetchone()
    return int(row["c"] or 0)


def _news_mentions_for_tags(conn: sqlite3.Connection, tags: list[str]) -> int:
    if not tags:
        return 0
    clauses = " OR ".join("LOWER(n.title) LIKE ? OR LOWER(g.title) LIKE ?" for _ in tags)
    params: list[Any] = []
    for t in tags:
        pat = f"%{t.lower()}%"
        params.extend([pat, pat])
    row = conn.execute(
        f"""
        SELECT COUNT(*) AS c FROM news_items n
        LEFT JOIN games g ON g.id = n.game_id
        WHERE {clauses}
        """,
        params,
    ).fetchone()
    return int(row["c"] or 0)


def _price_bands_for_combo(conn: sqlite3.Connection, tags: list[str]) -> list[dict[str, Any]]:
    game_tags = combo_svc._game_tag_sets(conn)
    needed = {combo_svc.normalize_tag(t) for t in tags}
    gids = [gid for gid, ts in game_tags.items() if needed.issubset(ts)]
    return _price_bands_for_ids(conn, gids)


def _picks_high_score_low_competition(conn: sqlite3.Connection, limit: int) -> list[dict[str, Any]]:
    opp = combo_svc.opportunities(conn, limit=12, min_single=2, mode="tracks")
    sparse_labels: dict[str, int] = {}
    for it in opp.get("opportunities") or []:
        co = int(it.get("count") or 0)
        if co <= 10:
            sparse_labels[it.get("label") or ""] = co

    rows = [
        _row(r)
        for r in conn.execute(
            """
            SELECT g.id, g.title, g.platform, g.store_url, g.created_at,
                   ps.price, ps.is_free, ps.discount_pct,
                   r.score,
                   GROUP_CONCAT(DISTINCT t.tag) AS tags_csv
            FROM games g
            LEFT JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            LEFT JOIN ratings r ON r.id = (
                SELECT id FROM ratings WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            LEFT JOIN tags t ON t.game_id = g.id
            WHERE r.score IS NOT NULL AND r.score >= 8.0
            GROUP BY g.id
            ORDER BY r.score DESC, ps.price ASC
            LIMIT ?
            """,
            (limit * 3,),
        )
    ]

    items: list[dict[str, Any]] = []
    for row in rows:
        tag_list = [t.strip() for t in (row.get("tags_csv") or "").split(",") if t.strip()][:6]
        combo_count = None
        for lbl, co in sparse_labels.items():
            parts = [p.strip() for p in lbl.replace("+", " + ").split(" + ") if p.strip()]
            if len(parts) >= 2 and all(p in tag_list for p in parts):
                combo_count = co
                break
        if combo_count is None:
            combo_count = len(tag_list)  # fallback proxy

        score = float(row["score"])
        co = combo_count or 99
        why = (
            f"口碑 {score} 分"
            + (f"，同类仅约 {co} 款" if co <= 10 else "")
            + "，竞争不算最挤"
        )
        items.append(
            {
                "id": row["id"],
                "title": row["title"],
                "platform": row["platform"],
                "store_url": row.get("store_url"),
                "score": score,
                "price": row.get("price"),
                "is_free": row.get("is_free"),
                "discount_pct": row.get("discount_pct"),
                "tags": tag_list,
                "why_here": why,
                "pick_type": "high_score_low_competition",
                "competition_count": co,
                "confidence": _confidence_level(co if co <= 20 else 5),
                "created_at": row.get("created_at"),
            }
        )
        if len(items) >= limit:
            break
    return items


def _picks_new_games(conn: sqlite3.Connection, limit: int) -> list[dict[str, Any]]:
    rows = [
        _row(r)
        for r in conn.execute(
            """
            SELECT g.id, g.title, g.platform, g.store_url, g.created_at,
                   ps.price, ps.is_free,
                   r.score,
                   GROUP_CONCAT(DISTINCT t.tag) AS tags_csv
            FROM games g
            LEFT JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            LEFT JOIN ratings r ON r.id = (
                SELECT id FROM ratings WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            LEFT JOIN tags t ON t.game_id = g.id
            WHERE datetime(g.created_at) >= datetime('now', '-30 days')
            GROUP BY g.id
            ORDER BY g.created_at DESC
            LIMIT ?
            """,
            (limit,),
        )
    ]
    return [
        {
            "id": row["id"],
            "title": row["title"],
            "platform": row["platform"],
            "store_url": row.get("store_url"),
            "score": row.get("score"),
            "price": row.get("price"),
            "is_free": row.get("is_free"),
            "tags": [t.strip() for t in (row.get("tags_csv") or "").split(",") if t.strip()][:6],
            "why_here": "近 30 天新入库"
            + (f"，已有 {row['score']} 分口碑" if row.get("score") else "，口碑还在积累"),
            "pick_type": "new",
            "confidence": "medium" if row.get("score") else "low",
            "created_at": row.get("created_at"),
        }
        for row in rows
    ]


def _picks_cross_platform(conn: sqlite3.Connection, limit: int) -> list[dict[str, Any]]:
    rows = [
        _row(r)
        for r in conn.execute(
            """
            SELECT LOWER(TRIM(g.title)) AS title_key,
                   MIN(g.title) AS title,
                   MIN(g.id) AS id,
                   COUNT(DISTINCT g.platform) AS platform_n,
                   GROUP_CONCAT(DISTINCT g.platform) AS platforms,
                   MAX(r.score) AS score,
                   MIN(ps.price) AS min_price
            FROM games g
            LEFT JOIN ratings r ON r.id = (
                SELECT id FROM ratings WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            LEFT JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE g.title IS NOT NULL AND TRIM(g.title) != ''
            GROUP BY LOWER(TRIM(g.title))
            HAVING platform_n >= 2
            ORDER BY platform_n DESC, score DESC
            LIMIT ?
            """,
            (limit,),
        )
    ]
    return [
        {
            "id": row["id"],
            "title": row["title"],
            "platform": (row.get("platforms") or "").split(",")[0] or "steam",
            "platforms": row.get("platforms"),
            "platform_n": row.get("platform_n"),
            "score": row.get("score"),
            "price": row.get("min_price"),
            "tags": [],
            "why_here": f"在 {row['platform_n']} 个平台都出现，说明市场认可度高",
            "pick_type": "cross_platform",
            "confidence": _confidence_level(int(row["platform_n"] or 2)),
        }
        for row in rows
    ]


def _opportunity_matrix(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Scatter points: demand (tag heat) × scarcity (low co-occurrence)."""
    out = []
    for it in items:
        ca = float(it.get("tag_a_count") or 0)
        cb = float(it.get("tag_b_count") or 0)
        co = float(it.get("count") or 0)
        expected = float(it.get("expected") or 0.5)
        demand = round((ca + cb) / 2, 1)
        scarcity = round(max(0.0, 1.0 - co / max(expected, 0.5)), 3)
        out.append(
            {
                "label": it.get("label"),
                "tags": it.get("tags"),
                "demand": demand,
                "scarcity": scarcity,
                "combo_count": int(co),
                "potential_score": it.get("potential_score"),
                "avg_score": it.get("avg_score"),
                "rationale": it.get("rationale"),
                "quadrant": _quadrant(demand, scarcity, co),
            }
        )
    return out


def _quadrant(demand: float, scarcity: float, co: float) -> str:
    hot = demand >= 4
    blank = scarcity >= 0.55 or co <= 1
    if hot and blank:
        return "空白机会"
    if hot and not blank:
        return "过热赛道"
    if not hot and blank:
        return "冷门空白"
    return "观望"


def _competition_density(
    conn: sqlite3.Connection, combos: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Competition density for top combos: count, score band, price band."""
    result = []
    for c in combos[:10]:
        tags = c.get("tags") or []
        if len(tags) < 2:
            continue
        q = combo_svc.query_combo(conn, tags)
        gids = [int(g["id"]) for g in (q.get("games") or []) if g.get("id") is not None]
        # Expand ids via full match set when summaries are truncated
        if int(q.get("count") or 0) > len(gids):
            game_tags = combo_svc._game_tag_sets(conn)
            needed = {combo_svc.normalize_tag(t) for t in tags}
            gids = [gid for gid, ts in game_tags.items() if needed.issubset(ts)]

        avg_score = q.get("avg_score") if q.get("avg_score") is not None else c.get("avg_score")
        platforms = q.get("platforms") or c.get("platforms") or {}
        full_count = q.get("count") if q.get("count") is not None else c.get("count")
        price_hist = _price_bands_for_ids(conn, gids)
        score_hist = _score_bands_for_ids(conn, gids)

        n = int(full_count or 0)
        if n >= 12:
            density = "拥挤"
        elif n >= 5:
            density = "中等"
        elif n >= 2:
            density = "尚可切入"
        else:
            density = "稀疏"

        result.append(
            {
                "label": c.get("label"),
                "tags": tags,
                "count": n,
                "density": density,
                "avg_score": avg_score,
                "platforms": platforms,
                "price_bands": price_hist,
                "score_bands": score_hist,
                "share_pct": c.get("share_pct"),
                "games": (q.get("games") or c.get("games") or [])[:3],
            }
        )
    return result


def _price_bands_for_ids(conn: sqlite3.Connection, game_ids: list[int]) -> list[dict[str, Any]]:
    if not game_ids:
        return [{"bin": b[2], "count": 0} for b in PRICE_BINS]
    placeholders = ",".join("?" * len(game_ids))
    rows = [
        _row(r)
        for r in conn.execute(
            f"""
            SELECT ps.price, ps.is_free
            FROM games g
            JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE g.id IN ({placeholders})
            """,
            game_ids,
        )
    ]
    hist = []
    for lo, hi, label in PRICE_BINS:
        if label == "免费":
            n = sum(1 for p in rows if p.get("is_free"))
        else:
            n = sum(
                1
                for p in rows
                if not p.get("is_free")
                and p.get("price") is not None
                and lo <= float(p["price"]) < hi
            )
        hist.append({"bin": label, "count": n})
    return hist


def _score_bands_for_ids(conn: sqlite3.Connection, game_ids: list[int]) -> list[dict[str, Any]]:
    if not game_ids:
        return [{"bin": b[2], "count": 0} for b in SCORE_BINS]
    placeholders = ",".join("?" * len(game_ids))
    rows = [
        r["score"]
        for r in conn.execute(
            f"""
            SELECT r.score
            FROM games g
            JOIN ratings r ON r.id = (
                SELECT id FROM ratings WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE g.id IN ({placeholders}) AND r.score IS NOT NULL
            """,
            game_ids,
        )
    ]
    hist = []
    for lo, hi, label in SCORE_BINS:
        n = sum(1 for s in rows if lo <= float(s) < hi)
        hist.append({"bin": label, "count": n})
    return hist


def _track_cards(
    opportunities: list[dict[str, Any]], competition: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Investable playstyle track cards for YC scanning."""
    dens_map = {c["label"]: c for c in competition}
    cards = []
    for it in opportunities[:8]:
        label = it.get("label") or ""
        dens = dens_map.get(label)
        cards.append(
            {
                "label": label,
                "tags": it.get("tags"),
                "signal": _quadrant(
                    (float(it.get("tag_a_count") or 0) + float(it.get("tag_b_count") or 0)) / 2,
                    max(
                        0.0,
                        1.0
                        - float(it.get("count") or 0) / max(float(it.get("expected") or 0.5), 0.5),
                    ),
                    float(it.get("count") or 0),
                ),
                "combo_count": it.get("count"),
                "potential_score": it.get("potential_score"),
                "avg_score": it.get("avg_score"),
                "density": dens.get("density") if dens else ("空白" if (it.get("count") or 0) <= 1 else "—"),
                "rationale": it.get("rationale"),
                "platforms": it.get("platforms") or {},
                "games": (it.get("games") or [])[:3],
            }
        )
    return cards


def _why_now_timeline(
    conn: sqlite3.Connection,
    epic_free: list[dict[str, Any]],
    taptap_rankings: dict[str, Any],
    latest_prices: list[dict[str, Any]],
) -> dict[str, Any]:
    events: list[dict[str, Any]] = []

    # News heat by day
    news_days = [
        _row(r)
        for r in conn.execute(
            """
            SELECT date(COALESCE(published_at, captured_at)) AS day, COUNT(*) AS n
            FROM news_items
            GROUP BY date(COALESCE(published_at, captured_at))
            ORDER BY day DESC
            LIMIT 14
            """
        )
    ]
    for d in reversed(news_days):
        if d.get("day"):
            events.append(
                {
                    "day": d["day"],
                    "kind": "资讯热度",
                    "title": f"资讯入库 {d['n']} 条",
                    "detail": "跨平台资讯抓取量（窗口信号，非情绪指数）",
                    "weight": int(d["n"] or 0),
                }
            )

    # Discount wave
    deep = [
        p
        for p in latest_prices
        if not p.get("is_free") and int(p.get("discount_pct") or 0) >= 40
    ]
    if deep:
        events.append(
            {
                "day": _now_iso()[:10],
                "kind": "折扣潮",
                "title": f"深折扣（≥40%）{len(deep)} 款",
                "detail": "、".join(str(p.get("title")) for p in deep[:4]),
                "weight": len(deep),
            }
        )

    for g in epic_free[:6]:
        events.append(
            {
                "day": (g.get("captured_at") or "")[:10] or _now_iso()[:10],
                "kind": "限免",
                "title": f"Epic 限免/免费：{g.get('title')}",
                "detail": "限免窗口可影响品类曝光与获客预期",
                "weight": 3,
            }
        )

    for r in (taptap_rankings.get("items") or [])[:8]:
        if r.get("is_new") or (r.get("rank_delta") is not None and abs(int(r["rank_delta"])) >= 3):
            delta = r.get("rank_delta")
            move = (
                "新进榜"
                if r.get("is_new")
                else (f"↑{delta}" if delta and delta > 0 else f"↓{abs(delta or 0)}")
            )
            events.append(
                {
                    "day": (taptap_rankings.get("snapshot_at") or "")[:10] or _now_iso()[:10],
                    "kind": "排行变动",
                    "title": f"TapTap #{r.get('rank')} {r.get('title')} {move}",
                    "detail": taptap_rankings.get("note") or "",
                    "weight": abs(int(delta or 5)),
                }
            )

    events.sort(key=lambda e: (e.get("day") or "", -int(e.get("weight") or 0)), reverse=True)
    return {
        "events": events[:40],
        "news_by_day": list(reversed(news_days)),
        "note": "Why now = 限免 / 折扣 / 排行变动 / 资讯量的时间窗口信号；需多次爬取才更有对比意义",
        "n": len(events),
    }


def _traction_proxies(
    conn: sqlite3.Connection, taptap_rankings: dict[str, Any]
) -> dict[str, Any]:
    steam_players = [
        _row(r)
        for r in conn.execute(
            """
            SELECT g.id, g.title, g.platform, pl.player_count, pl.captured_at
            FROM games g
            JOIN player_stats pl ON pl.id = (
                SELECT id FROM player_stats WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE g.platform='steam' AND pl.player_count IS NOT NULL
            ORDER BY pl.player_count DESC
            LIMIT 12
            """
        )
    ]

    # Cross-platform title frequency (normalized lowercase title)
    cross = [
        _row(r)
        for r in conn.execute(
            """
            SELECT LOWER(TRIM(title)) AS title_key,
                   MIN(title) AS title,
                   COUNT(DISTINCT platform) AS platform_n,
                   GROUP_CONCAT(DISTINCT platform) AS platforms
            FROM games
            WHERE title IS NOT NULL AND TRIM(title) != ''
            GROUP BY LOWER(TRIM(title))
            HAVING platform_n >= 2
            ORDER BY platform_n DESC, title
            LIMIT 15
            """
        )
    ]

    items: list[dict[str, Any]] = []
    for p in steam_players:
        items.append(
            {
                "kind": "Steam 在线",
                "title": p.get("title"),
                "value": p.get("player_count"),
                "unit": "瞬时在线",
                "platform": "steam",
                "captured_at": p.get("captured_at"),
                "limit": "瞬时公开值，非 DAU/留存",
            }
        )
    for r in (taptap_rankings.get("items") or [])[:10]:
        items.append(
            {
                "kind": "TapTap 热度榜",
                "title": r.get("title"),
                "value": r.get("rank"),
                "unit": "名次",
                "platform": "taptap",
                "captured_at": taptap_rankings.get("snapshot_at"),
                "limit": "榜单名次代理热度，非预约/下载实数（除非详情页另有字段）",
            }
        )
    for c in cross:
        items.append(
            {
                "kind": "跨平台出现",
                "title": c.get("title"),
                "value": c.get("platform_n"),
                "unit": "平台数",
                "platform": c.get("platforms"),
                "captured_at": None,
                "limit": "标题归一匹配，可能有同名误伤；仅表示多商店出现频次",
            }
        )

    return {
        "items": items,
        "steam_online": steam_players,
        "taptap_hot": (taptap_rankings.get("items") or [])[:15],
        "cross_platform": cross,
        "note": (
            "Traction 代理：Steam 瞬时在线、TapTap 榜、跨平台出现频次。"
            "诚实局限：不等于收入/留存；样本随爬取范围变化。"
        ),
        "n": len(items),
    }


def _thesis_template(
    pick: dict[str, Any],
    why: dict[str, Any],
    traction: dict[str, Any],
    confidence: Any,
) -> str:
    tags = pick.get("tags") or []
    label = pick.get("label") or " + ".join(tags)
    co = pick.get("count")
    ca, cb = pick.get("tag_a_count"), pick.get("tag_b_count")
    expected = pick.get("expected")
    avg = pick.get("avg_score")
    games = pick.get("games") or []
    reps = "、".join(str(g.get("title")) for g in games[:3]) or "（库内代表作不足）"
    why_n = len(why.get("events") or [])
    steam_n = len(traction.get("steam_online") or [])

    lines = [
        f"## 品类投资 Thesis：{label}",
        "",
        f"**Market**：标签「{' × '.join(str(t) for t in tags)}」在库内"
        + (
            f"分别约 {ca}/{cb} 款相关，共现 {co} 款"
            if ca is not None and cb is not None
            else f"共现约 {co} 款"
        )
        + (f"（独立预期 ≈ {expected}）" if expected is not None else "")
        + "。",
        f"**Competition**：代表作样本均分 {avg if avg is not None else 'N/A'}；"
        f"代表作：{reps}。密度随共现数上升而变拥挤。",
        f"**Why now**：近窗抓取到 {why_n} 条时间信号（限免/折扣/排行/资讯）；"
        "窗口需连续爬取才更有对比意义。",
        f"**Traction proxies**：Steam 在线样本 {steam_n} 条；TapTap 热度榜与跨平台出现频次见看板。"
        "均为非财务代理。",
        f"**置信**：{confidence or '中（库内启发式）'}。",
        "",
        f"**一句话**：{pick.get('rationale') or '高需求标签 × 相对低供给组合，值得早期团队做差异化切入。'}",
        "",
        "_本短文由真实爬虫统计模板生成，非投资建议。_",
    ]
    return "\n".join(lines)


def _try_llm_thesis(pick: dict[str, Any], template: str) -> dict[str, Any]:
    try:
        from urllib import request
        import json

        api_key = os.environ["OPENAI_API_KEY"]
        base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        prompt = (
            "你是面向 YC 早期投资人的游戏赛道分析助手。"
            "基于下列真实统计草稿，写一篇中文品类投资 thesis（250–400 字），"
            "结构含 Market / Why now / Competition / Traction 局限 / 可投切入点。"
            "禁止编造未给出的财务或用户数据。\n\n"
            f"{template}\n\n统计摘要：{json.dumps({'label': pick.get('label'), 'count': pick.get('count'), 'potential': pick.get('potential_score'), 'avg_score': pick.get('avg_score')}, ensure_ascii=False)}"
        )
        body = json.dumps(
            {
                "model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
                "messages": [
                    {"role": "system", "content": "只输出 thesis 正文，不要前言。"},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.55,
            }
        ).encode("utf-8")
        req = request.Request(
            f"{base}/chat/completions",
            data=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = data["choices"][0]["message"]["content"].strip()
        if text:
            return {"status": "ok", "text": text}
        return {"status": "empty"}
    except Exception as exc:  # noqa: BLE001 — fail open to template
        return {"status": f"unavailable: {exc}"}


def _taptap_rank_moves(
    conn: sqlite3.Connection, *, category: str = "hot", limit: int = 20
) -> dict[str, Any]:
    snaps = [
        r["ts"]
        for r in conn.execute(
            """
            SELECT DISTINCT captured_at AS ts
            FROM rankings
            WHERE platform='taptap' AND category=?
            ORDER BY captured_at DESC
            LIMIT 2
            """,
            (category,),
        )
    ]
    if not snaps:
        return {
            "category": category,
            "snapshot_at": None,
            "prev_snapshot_at": None,
            "items": [],
            "note": "尚无 TapTap 排行快照",
            "n": 0,
        }

    latest = snaps[0]
    prev = snaps[1] if len(snaps) > 1 else None

    current = {
        r["platform_id"]: _row(r)
        for r in conn.execute(
            """
            SELECT rank, platform_id, title, score, game_id, captured_at
            FROM rankings
            WHERE platform='taptap' AND category=? AND captured_at=?
            ORDER BY rank ASC
            LIMIT ?
            """,
            (category, latest, limit),
        )
    }
    previous: dict[str, dict] = {}
    if prev:
        previous = {
            r["platform_id"]: _row(r)
            for r in conn.execute(
                """
                SELECT rank, platform_id, title, score
                FROM rankings
                WHERE platform='taptap' AND category=? AND captured_at=?
                """,
                (category, prev),
            )
        }

    items = []
    for _pid, row in sorted(current.items(), key=lambda x: x[1]["rank"]):
        old = previous.get(_pid)
        delta = None
        if old is not None:
            delta = int(old["rank"]) - int(row["rank"])  # positive = rose
        items.append(
            {
                **row,
                "prev_rank": old["rank"] if old else None,
                "rank_delta": delta,
                "is_new": old is None and prev is not None,
            }
        )

    return {
        "category": category,
        "snapshot_at": latest,
        "prev_snapshot_at": prev,
        "items": items,
        "note": (
            "对比最近两次爬取快照的名次变化"
            if prev
            else "仅一次快照，名次变化需再次「立即更新」后可见"
        ),
        "n": len(items),
    }
