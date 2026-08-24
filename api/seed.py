"""Seed demo data when the SQLite database is empty."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone


def _iso(days_ago: float = 0, hours_ago: float = 0) -> str:
    dt = datetime.now(timezone.utc) - timedelta(days=days_ago, hours=hours_ago)
    return dt.replace(microsecond=0).isoformat()


GAMES = [
    {
        "title": "Counter-Strike 2",
        "platform": "steam",
        "platform_id": "730",
        "developer": "Valve",
        "publisher": "Valve",
        "release_date": "2023-09-27",
        "description": "全球顶尖竞技射击游戏，反恐精英系列续作。",
        "cover_url": "https://cdn.cloudflare.steamstatic.com/steam/apps/730/header.jpg",
        "store_url": "https://store.steampowered.com/app/730/",
        "price": 0,
        "original_price": 0,
        "is_free": 1,
        "score": 8.6,
        "review_count": 3200000,
        "review_label": "特别好评",
        "players": [890000, 920000, 950000, 880000, 910000, 1000000, 980000],
        "genres": ["射击", "竞技", "多人"],
        "tags": ["FPS", "对抗", "电子竞技"],
    },
    {
        "title": "艾尔登法环",
        "platform": "steam",
        "platform_id": "1245620",
        "developer": "FromSoftware",
        "publisher": "Bandai Namco",
        "release_date": "2022-02-25",
        "description": "开放世界动作 RPG，魂系列集大成之作。",
        "cover_url": "https://cdn.cloudflare.steamstatic.com/steam/apps/1245620/header.jpg",
        "store_url": "https://store.steampowered.com/app/1245620/",
        "price_history": [298, 268, 248, 198, 248, 298, 238],
        "original_price": 298,
        "score": 9.4,
        "review_count": 780000,
        "review_label": "好评如潮",
        "players": [120000, 115000, 130000, 140000, 125000, 150000, 145000],
        "genres": ["动作角色扮演", "开放世界"],
        "tags": ["魂like", "黑暗奇幻", "探索"],
    },
    {
        "title": "黑神话：悟空",
        "platform": "steam",
        "platform_id": "2358720",
        "developer": "Game Science",
        "publisher": "Game Science",
        "release_date": "2024-08-20",
        "description": "以西游记为背景的动作角色扮演游戏。",
        "cover_url": "https://cdn.cloudflare.steamstatic.com/steam/apps/2358720/header.jpg",
        "store_url": "https://store.steampowered.com/app/2358720/",
        "price_history": [268, 268, 248, 228, 268, 248, 228],
        "original_price": 268,
        "score": 9.1,
        "review_count": 620000,
        "review_label": "好评如潮",
        "players": [210000, 195000, 180000, 220000, 240000, 200000, 215000],
        "genres": ["动作", "角色扮演"],
        "tags": ["神话", "单人", "国产"],
    },
    {
        "title": "Fortnite",
        "platform": "epic",
        "platform_id": "fn:fortnite",
        "developer": "Epic Games",
        "publisher": "Epic Games",
        "release_date": "2017-07-25",
        "description": "大逃杀与建造结合的免费多人在线游戏。",
        "cover_url": "",
        "store_url": "https://store.epicgames.com/zh-CN/p/fortnite",
        "price": 0,
        "original_price": 0,
        "is_free": 1,
        "score": 8.2,
        "review_count": 0,
        "review_label": "热门",
        "genres": ["射击", "大逃杀"],
        "tags": ["免费", "多人", "建造"],
    },
    {
        "title": "Genshin Impact",
        "platform": "epic",
        "platform_id": "fn:genshin",
        "developer": "miHoYo",
        "publisher": "miHoYo",
        "release_date": "2020-09-28",
        "description": "开放世界动作 RPG，跨平台热门。",
        "cover_url": "",
        "store_url": "https://store.epicgames.com/zh-CN/p/genshin-impact",
        "price": 0,
        "original_price": 0,
        "is_free": 1,
        "score": 8.8,
        "review_count": 0,
        "review_label": "好评",
        "genres": ["动作角色扮演", "开放世界", "二次元"],
        "tags": ["免费", "探索", "抽卡"],
    },
    {
        "title": "Alan Wake 2",
        "platform": "epic",
        "platform_id": "fn:alanwake2",
        "developer": "Remedy Entertainment",
        "publisher": "Epic Games Publishing",
        "release_date": "2023-10-27",
        "description": "叙事驱动的生存恐怖续作。",
        "cover_url": "",
        "store_url": "https://store.epicgames.com/zh-CN/p/alan-wake-2",
        "price_history": [268, 248, 198, 168, 198, 228, 188],
        "original_price": 268,
        "score": 9.0,
        "review_count": 0,
        "review_label": "神作",
        "genres": ["恐怖", "冒险", "叙事"],
        "tags": ["惊悚", "单人", "故事驱动"],
    },
    {
        "title": "原神",
        "platform": "taptap",
        "platform_id": "168332",
        "developer": "米哈游",
        "publisher": "米哈游",
        "release_date": "2020-09-28",
        "description": "开放世界冒险 RPG，TapTap 高分常青树。",
        "cover_url": "",
        "store_url": "https://www.taptap.cn/app/168332",
        "price": 0,
        "original_price": 0,
        "is_free": 1,
        "score": 8.7,
        "review_count": 890000,
        "review_label": "推荐",
        "genres": ["角色扮演", "开放世界", "二次元"],
        "tags": ["免费", "探索", "联机"],
    },
    {
        "title": "鸣潮",
        "platform": "taptap",
        "platform_id": "244439",
        "developer": "库洛游戏",
        "publisher": "库洛游戏",
        "release_date": "2024-05-23",
        "description": "开放世界动作 RPG，高战斗手感。",
        "cover_url": "",
        "store_url": "https://www.taptap.cn/app/244439",
        "price": 0,
        "original_price": 0,
        "is_free": 1,
        "score": 7.9,
        "review_count": 210000,
        "review_label": "热门",
        "genres": ["动作", "角色扮演", "二次元"],
        "tags": ["免费", "战斗", "抽卡"],
    },
    {
        "title": "绝区零",
        "platform": "taptap",
        "platform_id": "221654",
        "developer": "米哈游",
        "publisher": "米哈游",
        "release_date": "2024-07-04",
        "description": "都市奇幻动作 RPG。",
        "cover_url": "",
        "store_url": "https://www.taptap.cn/app/221654",
        "price": 0,
        "original_price": 0,
        "is_free": 1,
        "score": 8.3,
        "review_count": 340000,
        "review_label": "推荐",
        "genres": ["动作", "角色扮演", "二次元"],
        "tags": ["免费", "都市", "抽卡"],
    },
    {
        "title": "三角洲行动",
        "platform": "taptap",
        "platform_id": "725999",
        "developer": "腾讯光子",
        "publisher": "腾讯",
        "release_date": "2024-09-26",
        "description": "战术射击，提取射击玩法崛起代表。",
        "cover_url": "",
        "store_url": "https://www.taptap.cn/app/725999",
        "price": 0,
        "original_price": 0,
        "is_free": 1,
        "score": 8.1,
        "review_count": 156000,
        "review_label": "热门",
        "genres": ["射击", "战术"],
        "tags": ["提取射击", "多人", "免费"],
    },
    {
        "title": "艾尔登法环",
        "platform": "epic",
        "platform_id": "fn:eldenring",
        "developer": "FromSoftware",
        "publisher": "Bandai Namco",
        "release_date": "2022-02-25",
        "description": "Epic 商店版本，便于跨平台比价演示。",
        "cover_url": "",
        "store_url": "https://store.epicgames.com/zh-CN/p/elden-ring",
        "price_history": [298, 268, 228, 188, 228, 268, 208],
        "original_price": 298,
        "score": 9.3,
        "review_count": 0,
        "review_label": "神作",
        "genres": ["动作角色扮演", "开放世界"],
        "tags": ["魂like", "黑暗奇幻"],
    },
    {
        "title": "黑神话：悟空",
        "platform": "epic",
        "platform_id": "fn:wukong",
        "developer": "Game Science",
        "publisher": "Game Science",
        "release_date": "2024-08-20",
        "description": "Epic 商店版本。",
        "cover_url": "",
        "store_url": "https://store.epicgames.com/zh-CN/p/black-myth-wukong",
        "price_history": [268, 268, 248, 218, 248, 268, 238],
        "original_price": 268,
        "score": 9.0,
        "review_count": 0,
        "review_label": "好评",
        "genres": ["动作", "角色扮演"],
        "tags": ["神话", "国产"],
    },
]

NEWS = [
    ("steam", "730", "CS2 新赛季通行证上线，武器箱掉率调整", "Valve 公布新赛季内容与经济改动说明。", 0.5),
    ("steam", "2358720", "黑神话：悟空 1.0.14 更新：性能与 Boss 平衡", "针对高端显卡与部分 Boss 机制做了优化。", 1),
    ("steam", "1245620", "艾尔登法环夜之国度 DLC 预告解析", "社区拆解最新预告中的地图与 Boss 线索。", 1.5),
    ("epic", "fn:fortnite", "Fortnite 新章节地图重做，建筑系统回归讨论", "本季地图大幅改版，建造权重再平衡。", 0.8),
    ("epic", "fn:genshin", "原神 5.x 版本前瞻：新区域与角色曝光", "Epic / 全平台同步更新节奏。", 2),
    ("epic", "fn:alanwake2", "Alan Wake 2 限时史低，附赠 Night Springs", "Epic 周促开启，叙事粉丝入手窗口。", 0.3),
    ("taptap", "168332", "原神新活动「千灯的邀约」上线", "限时活动与材料双倍开放。", 0.4),
    ("taptap", "244439", "鸣潮版本更新：新共鸣者与联机副本", "战斗手感与联机体验持续打磨。", 1.2),
    ("taptap", "725999", "三角洲行动排位赛季开启，提取射击热度攀升", "TapTap 热榜持续霸榜。", 0.6),
    ("taptap", "221654", "绝区零新剧集上线，代理人养成活动", "都市动作 RPG 内容更新。", 2.5),
    ("steam", None, "Steam 春季特卖前瞻：开放世界与魂like 折扣预测", "基于历史折扣节奏的情报汇总。", 0.2),
    ("epic", None, "Epic 本周免费：《骑马与砍杀2》限免传闻澄清", "官方确认下周免费阵容。", 0.1),
]

RANKINGS = [
    ("hot", 1, "725999", "三角洲行动", 8.1),
    ("hot", 2, "168332", "原神", 8.7),
    ("hot", 3, "221654", "绝区零", 8.3),
    ("hot", 4, "244439", "鸣潮", 7.9),
    ("hot", 5, "700000", "无畏契约手游", 8.0),
    ("hot", 6, "700001", "和平精英", 7.6),
    ("hot", 7, "700002", "王者荣耀", 7.4),
    ("hot", 8, "700003", "逆水寒手游", 8.2),
    ("played", 1, "168332", "原神", 8.7),
    ("played", 2, "725999", "三角洲行动", 8.1),
    ("played", 3, "221654", "绝区零", 8.3),
    ("new", 1, "725999", "三角洲行动", 8.1),
    ("new", 2, "700004", "异环", 7.8),
    ("new", 3, "700005", "二重螺旋", 7.5),
]

LINKS = [
    ("艾尔登法环", "1245620", "fn:eldenring", None, None, 0.95),
    ("黑神话：悟空", "2358720", "fn:wukong", None, None, 0.98),
    ("原神 / Genshin Impact", None, "fn:genshin", None, "168332", 0.92),
]


def seed_demo_data(conn: sqlite3.Connection) -> dict:
    """Insert demo dataset. Returns summary counts."""
    game_ids: dict[tuple[str, str], int] = {}

    for g in GAMES:
        cur = conn.execute(
            """
            INSERT INTO games (title, platform, platform_id, developer, publisher,
                               release_date, description, cover_url, store_url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                g["title"],
                g["platform"],
                g["platform_id"],
                g.get("developer"),
                g.get("publisher"),
                g.get("release_date"),
                g.get("description"),
                g.get("cover_url") or None,
                g.get("store_url"),
            ),
        )
        gid = cur.lastrowid
        game_ids[(g["platform"], g["platform_id"])] = gid

        history = g.get("price_history")
        if history:
            for i, price in enumerate(reversed(history)):
                days_ago = len(history) - 1 - i
                orig = g.get("original_price") or price
                discount = round((1 - price / orig) * 100, 1) if orig else 0
                conn.execute(
                    """
                    INSERT INTO price_snapshots
                    (game_id, price, original_price, discount_pct, currency, is_free, captured_at)
                    VALUES (?, ?, ?, ?, 'CNY', 0, ?)
                    """,
                    (gid, price, orig, discount, _iso(days_ago=days_ago)),
                )
        else:
            price = g.get("price", 0)
            is_free = g.get("is_free", 1 if price == 0 else 0)
            for d in range(6, -1, -1):
                conn.execute(
                    """
                    INSERT INTO price_snapshots
                    (game_id, price, original_price, discount_pct, currency, is_free, captured_at)
                    VALUES (?, ?, ?, 0, 'CNY', ?, ?)
                    """,
                    (gid, price, g.get("original_price", price), is_free, _iso(days_ago=d)),
                )

        if g.get("score") is not None:
            base = float(g["score"])
            for d in range(6, -1, -1):
                jitter = ((d % 3) - 1) * 0.05
                conn.execute(
                    """
                    INSERT INTO ratings
                    (game_id, score, max_score, review_count, review_label, source, captured_at)
                    VALUES (?, ?, 10, ?, ?, ?, ?)
                    """,
                    (
                        gid,
                        round(base + jitter, 2),
                        g.get("review_count"),
                        g.get("review_label"),
                        g["platform"],
                        _iso(days_ago=d),
                    ),
                )

        for tag in g.get("tags") or []:
            conn.execute(
                "INSERT OR IGNORE INTO tags (game_id, tag, tag_type) VALUES (?, ?, 'tag')",
                (gid, tag),
            )
        for genre in g.get("genres") or []:
            conn.execute(
                "INSERT OR IGNORE INTO tags (game_id, tag, tag_type) VALUES (?, ?, 'genre')",
                (gid, genre),
            )

        players = g.get("players")
        if players:
            for i, count in enumerate(reversed(players)):
                days_ago = len(players) - 1 - i
                conn.execute(
                    """
                    INSERT INTO player_stats (game_id, player_count, source, captured_at)
                    VALUES (?, ?, 'steam_api', ?)
                    """,
                    (gid, count, _iso(days_ago=days_ago)),
                )

    for platform, pid, title, summary, days_ago in NEWS:
        gid = game_ids.get((platform, pid)) if pid else None
        conn.execute(
            """
            INSERT INTO news_items
            (game_id, platform, platform_id, title, url, summary, published_at, captured_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                gid,
                platform,
                pid,
                title,
                f"https://example.com/news/{platform}/{abs(hash(title)) % 10000}",
                summary,
                _iso(days_ago=days_ago),
                _iso(days_ago=days_ago),
            ),
        )

    now = _iso()
    for category, rank, pid, title, score in RANKINGS:
        gid = game_ids.get(("taptap", pid))
        conn.execute(
            """
            INSERT INTO rankings
            (platform, category, rank, game_id, platform_id, title, score, extra_json, captured_at)
            VALUES ('taptap', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                category,
                rank,
                gid,
                pid,
                title,
                score,
                json.dumps({"downloads": 1000000 // rank}, ensure_ascii=False),
                now,
            ),
        )

    for canonical, steam_id, epic_id, epic_offer, taptap_id, conf in LINKS:
        conn.execute(
            """
            INSERT INTO game_links
            (canonical_title, steam_id, epic_namespace, epic_offer_id, taptap_id, confidence)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (canonical, steam_id, epic_id, epic_offer, taptap_id, conf),
        )

    conn.commit()
    return {
        "games": len(GAMES),
        "news": len(NEWS),
        "rankings": len(RANKINGS),
        "seeded": True,
    }
