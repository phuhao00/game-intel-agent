"""Genre / tag combo analysis — co-occurrence, opportunities, saved ideas."""

from __future__ import annotations

import itertools
import os
import re
import sqlite3
from collections import defaultdict
from typing import Any

# Canonical display name ← aliases (lowered / stripped)
TAG_ALIASES: dict[str, str] = {
    "rpg": "RPG",
    "role-playing": "RPG",
    "role playing": "RPG",
    "roleplaying": "RPG",
    "角色扮演": "RPG",
    "arpg": "ARPG",
    "动作角色扮演": "ARPG",
    "动作rpg": "ARPG",
    "mmo": "MMO",
    "mmorpg": "MMO",
    "大型多人在线": "MMO",
    "网游": "MMO",
    "roguelike": "Roguelike",
    "roguelite": "Roguelike",
    "肉鸽": "Roguelike",
    "rogue-like": "Roguelike",
    "deck-building": "Deck-building",
    "deckbuilding": "Deck-building",
    "deck building": "Deck-building",
    "卡组构筑": "Deck-building",
    "卡牌构筑": "Deck-building",
    "card": "Card",
    "卡牌": "Card",
    "fps": "FPS",
    "射击": "射击",
    "开放世界": "开放世界",
    "open world": "开放世界",
    "open-world": "开放世界",
    "二次元": "二次元",
    "soulslike": "魂like",
    "魂like": "魂like",
    "souls-like": "魂like",
    "survival": "Survival",
    "生存": "Survival",
    "horror": "恐怖",
    "恐怖": "恐怖",
    "strategy": "Strategy",
    "策略": "Strategy",
    "simulation": "Simulation",
    "模拟": "Simulation",
    "puzzle": "Puzzle",
    "解谜": "Puzzle",
    "metroidvania": "Metroidvania",
    "类银河战士": "Metroidvania",
    "extraction": "Extraction",
    "提取射击": "Extraction",
    "battle royale": "大逃杀",
    "大逃杀": "大逃杀",
    "塔防": "Tower Defense",
    "tower defense": "Tower Defense",
    "coop": "Co-op",
    "co-op": "Co-op",
    "合作": "Co-op",
    "多人": "Multiplayer",
    "multiplayer": "Multiplayer",
    "单人": "Singleplayer",
    "singleplayer": "Singleplayer",
    "indie": "Indie",
    "独立": "Indie",
    "叙事": "Narrative",
    "narrative": "Narrative",
    "冒险": "Adventure",
    "adventure": "Adventure",
    "动作": "Action",
    "action": "Action",
    "竞技": "Competitive",
    "战术": "Tactical",
    "tactical": "Tactical",
    "action & adventure": "Action & adventure",
    "action and adventure": "Action & adventure",
    "动作冒险": "Action & adventure",
    "shooter": "射击",
    "casual": "休闲",
    "休闲": "休闲",
    "platformer": "Platformer",
    "平台跳跃": "Platformer",
    "racing": "Racing",
    "竞速": "Racing",
    "sports": "Sports",
    "体育": "Sports",
    "stealth": "Stealth",
    "潜行": "Stealth",
    "sandbox": "Sandbox",
    "沙盒": "Sandbox",
    "crafting": "Crafting",
    "building": "Building",
    "moba": "MOBA",
    "survivor": "Survivor",
    "幸存者": "Survivor",
    "turn-based": "回合制",
    "回合制": "回合制",
    "first-person": "FPS",
    "第一人称": "FPS",
    "第一人称视角": "FPS",
    "第一视角": "FPS",
}

# Platform / feature / store-capability tags — never use as「赛道」axes
_JUNK_TAG_EXACT: set[str] = {
    # player mode (too generic as axis; Singleplayer down-weighted → excluded)
    "singleplayer",
    "multiplayer",
    "单人",
    "多人",
    "多人游戏",
    "online pvp",
    "online co-op",
    "lan pvp",
    "lan co-op",
    "shared/split screen",
    "cross-platform multiplayer",
    # store / platform features (Steam categories etc.)
    "family sharing",
    "家庭共享",
    "家庭分享",
    "cloud save",
    "cloud saves",
    "云存档",
    "云保存",
    "steam cloud",
    "steam 云",
    "steam云",
    "steam achievements",
    "steam 成就",
    "steam成就",
    "成就",
    "steam trading cards",
    "steam 集换式卡牌",
    "steam workshop",
    "steamvr",
    "controller support",
    "控制器支持",
    "full controller support",
    "完全支持控制器",
    "partial controller support",
    "remote play",
    "remote play together",
    "remote play on phone",
    "remote play on tablet",
    "remote play on tv",
    "captions available",
    "commentary available",
    "includes source sdk",
    "stats",
    "valve anti-cheat enabled",
    "in-app purchases",
    "应用内购买",
    "悬浮界面",
    "悬停界面",
    "overlay",
    "自定义音量控制",
    "full game",
    "applications",
    "freegames",
    "免费开玩",
    "抢先体验",
    "early access",
    "hdr",
    "4k",
    "60 fps",
    "120 fps",
    "翱翔天际",
    "无需应对快速反应事件",
    "立体声",
    "经典",
    "dualsense",
    "dualsense 控制器支持",
    # platforms / OS as fake genres
    "ps4",
    "ps5",
    "ps4™",
    "ps5™",
    "playstation 4",
    "playstation 5",
    "playstation4",
    "playstation5",
    "xbox",
    "xbox one",
    "xbox series x",
    "xbox series x|s",
    "windows",
    "pc",
    "mac",
    "linux",
    "tracked controller support",
    "vr support",
    "vr only",
    "good old game",
    "good old games",
    "gog",
    "epic games",
    "epic games store",
    "store",
}

_JUNK_TAG_SUBSTR: tuple[str, ...] = (
    "playstation",
    "family sharing",
    "cloud save",
    "steam cloud",
    "steam 云",
    "steam云",
    "steam 成就",
    "steam成就",
    "steam 集换",
    "steam 创意",
    "steam 排行",
    "steam 时间",
    "steam 输入",
    "steam 回合",
    "创意工坊",
    "trading card",
    "集换式卡牌",
    "controller",
    "控制器",
    "dualsense",
    "remote play",
    "家庭共享",
    "家庭分享",
    "云存档",
    "云保存",
    "悬浮界面",
    "悬停界面",
    "ps4",
    "ps5",
    "xbox series",
    "xbox one",
    "windows ",
    "steamvr",
    "应用内购买",
    "in-app purchase",
)

# Soft axes: never use as invest-track pair endpoints (Indie stays — meaningful for indie studios)
_SOFT_AXIS_TAGS: set[str] = {
    "Singleplayer",
    "Multiplayer",
}

# Preferred gameplay tags for invest「赛道」(after normalize)
_GAMEPLAY_ALLOW: set[str] = {
    "Action",
    "Adventure",
    "Action & adventure",
    "RPG",
    "ARPG",
    "Strategy",
    "Simulation",
    "Indie",
    "Roguelike",
    "FPS",
    "射击",
    "Survival",
    "恐怖",
    "Puzzle",
    "Metroidvania",
    "Extraction",
    "大逃杀",
    "Tower Defense",
    "Co-op",
    "Card",
    "Deck-building",
    "Narrative",
    "MMO",
    "开放世界",
    "魂like",
    "二次元",
    "Tactical",
    "Competitive",
    "休闲",
    "Platformer",
    "Racing",
    "Sports",
    "Stealth",
    "Sandbox",
    "Crafting",
    "Building",
    "MOBA",
    "Survivor",
    "回合制",
    "科幻",
    "奇幻",
    "幻想",
    "历史",
}


def _tag_key(raw: str) -> str:
    s = (raw or "").strip().lower()
    s = s.replace("_", " ").replace("－", "-").replace("—", "-")
    s = " ".join(s.split())
    return s


def is_junk_tag(raw: str) -> bool:
    """True for platform / store-feature / capability labels (not playstyle)."""
    if not raw or not str(raw).strip():
        return True
    key = _tag_key(str(raw))
    if key in _JUNK_TAG_EXACT:
        return True
    # trademark / platform markers
    if re.search(r"\bps[45]\b", key) or "™" in str(raw) and re.search(r"ps[45]", key):
        return True
    return any(sub in key for sub in _JUNK_TAG_SUBSTR)


def is_gameplay_tag(raw: str) -> bool:
    """Playstyle / genre / mechanic suitable for invest tracks."""
    if is_junk_tag(raw):
        return False
    canon = normalize_tag(raw)
    if canon in _SOFT_AXIS_TAGS:
        return False
    if canon in _GAMEPLAY_ALLOW:
        return True
    # Extra short CJK genre synonyms not yet aliased
    if canon in {"科幻", "奇幻", "幻想", "历史", "休闲", "射击", "恐怖", "回合制"}:
        return True
    return False


# Demo enrich: attach normalized genre tags to existing titles (OR IGNORE)
DEMO_TITLE_GENRES: dict[str, list[str]] = {
    "Counter-Strike 2": ["FPS", "Competitive", "Multiplayer", "射击"],
    "Dota 2": ["MOBA", "Multiplayer", "Competitive", "Strategy"],
    "Team Fortress 2": ["FPS", "Multiplayer", "射击", "Co-op"],
    "艾尔登法环": ["ARPG", "开放世界", "魂like", "RPG", "Action"],
    "黑神话：悟空": ["ARPG", "Action", "RPG", "魂like"],
    "Fortnite": ["大逃杀", "射击", "Multiplayer", "Building"],
    "Genshin Impact": ["ARPG", "开放世界", "二次元", "RPG", "Gacha"],
    "Alan Wake 2": ["恐怖", "Narrative", "Adventure", "Survival"],
    "原神": ["ARPG", "开放世界", "二次元", "RPG", "Gacha"],
    "鸣潮": ["ARPG", "Action", "二次元", "RPG"],
    "绝区零": ["ARPG", "Action", "二次元", "RPG", "Urban"],
    "三角洲行动": ["Extraction", "FPS", "Tactical", "射击", "Multiplayer"],
}

# Extra demo games for sparse combo coverage (only inserted if title missing)
EXTRA_DEMO_GAMES: list[dict[str, Any]] = [
    {
        "title": "Slay the Spire",
        "platform": "steam",
        "platform_id": "646570",
        "developer": "Mega Crit",
        "description": "Roguelike + Deck-building 经典组合代表作。",
        "store_url": "https://store.steampowered.com/app/646570/",
        "price": 68,
        "original_price": 68,
        "score": 9.6,
        "genres": ["Roguelike", "Deck-building", "Card", "Strategy", "Indie"],
        "tags": ["单人", "回合制"],
    },
    {
        "title": "Hades",
        "platform": "steam",
        "platform_id": "1145360",
        "developer": "Supergiant Games",
        "description": "Roguelike 动作与叙事深度结合。",
        "store_url": "https://store.steampowered.com/app/1145360/",
        "price": 82,
        "original_price": 82,
        "score": 9.5,
        "genres": ["Roguelike", "Action", "ARPG", "Narrative", "Indie"],
        "tags": ["神话", "单人"],
    },
    {
        "title": "World of Warcraft",
        "platform": "steam",
        "platform_id": "wow-demo",
        "developer": "Blizzard",
        "description": "MMO + RPG 教科书级组合（演示条目）。",
        "store_url": "https://worldofwarcraft.blizzard.com/",
        "price": 0,
        "is_free": 1,
        "score": 8.4,
        "genres": ["MMO", "RPG", "开放世界", "Fantasy"],
        "tags": ["多人", "社交"],
    },
    {
        "title": "Balatro",
        "platform": "steam",
        "platform_id": "2379780",
        "developer": "LocalThunk",
        "description": "Poker + Roguelike + Deck-building 创新组合。",
        "store_url": "https://store.steampowered.com/app/2379780/",
        "price": 52,
        "original_price": 52,
        "score": 9.7,
        "genres": ["Roguelike", "Deck-building", "Card", "Indie", "Poker"],
        "tags": ["单人", "策略"],
    },
    {
        "title": "Inscryption",
        "platform": "steam",
        "platform_id": "1092790",
        "developer": "Daniel Mullins Games",
        "description": "卡牌构筑与恐怖叙事的稀有组合。",
        "store_url": "https://store.steampowered.com/app/1092790/",
        "price": 68,
        "original_price": 68,
        "score": 9.3,
        "genres": ["Deck-building", "Card", "恐怖", "Narrative", "Indie"],
        "tags": ["单人", "解谜"],
    },
    {
        "title": "Deep Rock Galactic",
        "platform": "steam",
        "platform_id": "548430",
        "developer": "Ghost Ship Games",
        "description": "Co-op + Extraction + 射击 合作挖矿射击。",
        "store_url": "https://store.steampowered.com/app/548430/",
        "price": 78,
        "original_price": 78,
        "score": 9.4,
        "genres": ["Co-op", "Extraction", "射击", "FPS", "Survival"],
        "tags": ["多人", "合作"],
    },
    {
        "title": "Vampire Survivors",
        "platform": "steam",
        "platform_id": "1794680",
        "developer": "poncle",
        "description": "Roguelike + 幸存者射击的爆款玩法。",
        "store_url": "https://store.steampowered.com/app/1794680/",
        "price": 22,
        "original_price": 22,
        "score": 9.5,
        "genres": ["Roguelike", "Action", "Indie", "Survivor"],
        "tags": ["单人", "休闲"],
    },
    {
        "title": "最终幻想 XIV",
        "platform": "steam",
        "platform_id": "39210",
        "developer": "Square Enix",
        "description": "MMO + RPG + 叙事 旗舰级日式网游。",
        "store_url": "https://store.steampowered.com/app/39210/",
        "price": 0,
        "is_free": 1,
        "score": 9.0,
        "genres": ["MMO", "RPG", "Narrative", "Fantasy", "二次元"],
        "tags": ["多人", "社交"],
    },
]


def _meta_as_of(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT MAX(updated_at) AS t FROM games").fetchone()
    return row["t"] if row else None


def _score_distribution(conn: sqlite3.Connection, game_ids: list[int]) -> list[dict]:
    bins = [
        (0, 5, "<5"),
        (5, 6, "5–6"),
        (6, 7, "6–7"),
        (7, 8, "7–8"),
        (8, 9, "8–9"),
        (9, 10.01, "9–10"),
    ]
    if not game_ids:
        return [{"bin": label, "count": 0} for _, _, label in bins]
    placeholders = ",".join("?" * len(game_ids))
    scores = [
        float(r["score"])
        for r in conn.execute(
            f"""
            SELECT r.score FROM games g
            JOIN ratings r ON r.id = (
                SELECT id FROM ratings WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE g.id IN ({placeholders}) AND r.score IS NOT NULL
            """,
            game_ids,
        )
    ]
    out = []
    for lo, hi, label in bins:
        out.append({"bin": label, "count": sum(1 for s in scores if lo <= s < hi)})
    return out


def _price_bands(conn: sqlite3.Connection, game_ids: list[int]) -> list[dict]:
    bands = [
        ("免费", None, None),
        ("¥1–30", 0.01, 30),
        ("¥30–68", 30, 68),
        ("¥68–128", 68, 128),
        ("¥128–198", 128, 198),
        ("¥198+", 198, 1e9),
    ]
    if not game_ids:
        return [{"bin": b[0], "count": 0} for b in bands]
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
    out = []
    for label, lo, hi in bands:
        if label == "免费":
            n = sum(1 for r in rows if r.get("is_free"))
        else:
            n = sum(
                1
                for r in rows
                if not r.get("is_free")
                and r.get("price") is not None
                and lo <= float(r["price"]) < hi
            )
        out.append({"bin": label, "count": n})
    return out


def normalize_tag(raw: str) -> str:
    """Normalize tag casing / synonyms to a canonical label."""
    s = (raw or "").strip()
    if not s:
        return s
    key = s.lower().replace("_", " ").replace("－", "-").replace("—", "-")
    key = " ".join(key.split())
    if key in TAG_ALIASES:
        return TAG_ALIASES[key]
    # Title-case Latin tokens; keep CJK as-is
    if any("\u4e00" <= ch <= "\u9fff" for ch in s):
        return TAG_ALIASES.get(s, s)
    if s.isupper() and len(s) <= 5:
        return s
    return TAG_ALIASES.get(key, s[:1].upper() + s[1:] if s else s)


def _row(r: sqlite3.Row | None) -> dict[str, Any]:
    return dict(r) if r is not None else {}


def ensure_combo_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS combo_ideas (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            title           TEXT NOT NULL,
            tags_csv        TEXT NOT NULL,
            rationale       TEXT,
            source          TEXT NOT NULL DEFAULT 'user',
            score_hint      REAL,
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.commit()


def demo_seed_enabled() -> bool:
    """Demo seed/enrich is OFF by default; set FORCE_DEMO_SEED=1 to enable."""
    return os.environ.get("FORCE_DEMO_SEED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def enrich_combo_demo_data(conn: sqlite3.Connection) -> dict[str, Any]:
    """Attach normalized genres + insert demo combo games if missing.

    Disabled unless FORCE_DEMO_SEED=1 — never invent games/tags for production UX.
    """
    ensure_combo_schema(conn)
    if not demo_seed_enabled():
        return {
            "enabled": False,
            "enriched_tag_writes": 0,
            "extra_games_inserted": 0,
            "message": "演示 enrich 已关闭（需 FORCE_DEMO_SEED=1）",
        }

    tagged = 0
    for title, genres in DEMO_TITLE_GENRES.items():
        rows = conn.execute(
            "SELECT id FROM games WHERE title = ? COLLATE NOCASE", (title,)
        ).fetchall()
        for r in rows:
            gid = r["id"]
            for g in genres:
                canon = normalize_tag(g)
                conn.execute(
                    "INSERT OR IGNORE INTO tags (game_id, tag, tag_type) VALUES (?, ?, 'genre')",
                    (gid, canon),
                )
                tagged += 1

    inserted = 0
    for g in EXTRA_DEMO_GAMES:
        exists = conn.execute(
            "SELECT id FROM games WHERE platform=? AND platform_id=?",
            (g["platform"], g["platform_id"]),
        ).fetchone()
        if exists:
            gid = exists["id"]
        else:
            cur = conn.execute(
                """
                INSERT INTO games (title, platform, platform_id, developer, description, store_url)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    g["title"],
                    g["platform"],
                    g["platform_id"],
                    g.get("developer"),
                    g.get("description"),
                    g.get("store_url"),
                ),
            )
            gid = cur.lastrowid
            inserted += 1
            price = g.get("price", 0)
            is_free = g.get("is_free", 1 if price == 0 else 0)
            conn.execute(
                """
                INSERT INTO price_snapshots
                (game_id, price, original_price, discount_pct, currency, is_free)
                VALUES (?, ?, ?, 0, 'CNY', ?)
                """,
                (gid, price, g.get("original_price", price), is_free),
            )
            if g.get("score") is not None:
                conn.execute(
                    """
                    INSERT INTO ratings
                    (game_id, score, max_score, review_count, review_label, source)
                    VALUES (?, ?, 10, 0, '演示', ?)
                    """,
                    (gid, g["score"], g["platform"]),
                )

        for genre in g.get("genres") or []:
            conn.execute(
                "INSERT OR IGNORE INTO tags (game_id, tag, tag_type) VALUES (?, ?, 'genre')",
                (gid, normalize_tag(genre)),
            )
        for tag in g.get("tags") or []:
            conn.execute(
                "INSERT OR IGNORE INTO tags (game_id, tag, tag_type) VALUES (?, ?, 'tag')",
                (gid, normalize_tag(tag)),
            )

    conn.commit()
    return {
        "enabled": True,
        "enriched_tag_writes": tagged,
        "extra_games_inserted": inserted,
    }


def _game_tag_sets(
    conn: sqlite3.Connection,
    *,
    tag_types: tuple[str, ...] = ("genre", "tag"),
    gameplay_only: bool = False,
) -> dict[int, set[str]]:
    placeholders = ",".join("?" * len(tag_types))
    rows = conn.execute(
        f"""
        SELECT game_id, tag FROM tags
        WHERE tag_type IN ({placeholders})
        """,
        tag_types,
    ).fetchall()
    out: dict[int, set[str]] = defaultdict(set)
    for r in rows:
        raw = r["tag"]
        if gameplay_only:
            if not is_gameplay_tag(raw):
                continue
            out[int(r["game_id"])].add(normalize_tag(raw))
        else:
            canon = normalize_tag(raw)
            if is_junk_tag(raw) or is_junk_tag(canon):
                continue
            out[int(r["game_id"])].add(canon)
    return out


def _tag_counts(game_tags: dict[int, set[str]]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for tags in game_tags.values():
        for t in tags:
            counts[t] += 1
    return dict(counts)


def _pair_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def _cooccurrence(
    game_tags: dict[int, set[str]],
) -> dict[tuple[str, str], list[int]]:
    pairs: dict[tuple[str, str], list[int]] = defaultdict(list)
    for gid, tags in game_tags.items():
        uniq = sorted(tags)
        for a, b in itertools.combinations(uniq, 2):
            pairs[_pair_key(a, b)].append(gid)
    return pairs


def _multi_cooccurrence(
    game_tags: dict[int, set[str]],
    size: int,
) -> dict[tuple[str, ...], list[int]]:
    """N-gram tag co-occurrence (size=3 or 4). Keys are sorted tag tuples."""
    combos: dict[tuple[str, ...], list[int]] = defaultdict(list)
    if size < 3:
        return combos
    for gid, tags in game_tags.items():
        uniq = sorted(tags)
        if len(uniq) < size:
            continue
        for combo in itertools.combinations(uniq, size):
            combos[combo].append(gid)
    return combos


def _dominant_price_band(conn: sqlite3.Connection, game_ids: list[int]) -> str | None:
    bands = _price_bands(conn, game_ids)
    if not bands:
        return None
    top = max(bands, key=lambda x: x["count"])
    return top["bin"] if top["count"] > 0 else None


def _multi_confidence(count: int, universe: int) -> str:
    if universe < 8 or count < 1:
        return "低（样本不足，仅作线索）"
    if count < 3:
        return "低（共现样本偏少）"
    if universe < 40:
        return "中（库内共现启发式）"
    return "较高（样本较充足，仍非市场预测）"


def _multi_rationale(tags: list[str], count: int, total: int) -> str:
    label = " + ".join(tags)
    if count == 0:
        return f"库中尚无「{label}」三元/多元共现 — 可能是创新空白。"
    if count < 3:
        return (
            f"「{label}」仅 {count} 款共现（样本偏少），"
            f"占库内 {round(count / max(total, 1) * 100, 1)}% — 方向有趣但需更多验证。"
        )
    return (
        f"「{label}」已有 {count} 款同时具备，"
        f"占库内 {round(count / max(total, 1) * 100, 1)}% — "
        f"{'热门多元赛道' if count >= max(5, total * 0.1) else '中等规模细分组合'}。"
    )


def _game_summaries(conn: sqlite3.Connection, game_ids: list[int], limit: int = 8) -> list[dict]:
    if not game_ids:
        return []
    ids = game_ids[: max(limit * 3, limit)]
    placeholders = ",".join("?" * len(ids))
    rows = conn.execute(
        f"""
        SELECT g.id, g.title, g.platform, g.store_url,
               ps.price, ps.is_free,
               r.score, pl.player_count
        FROM games g
        LEFT JOIN price_snapshots ps ON ps.id = (
            SELECT id FROM price_snapshots WHERE game_id=g.id
            ORDER BY captured_at DESC LIMIT 1
        )
        LEFT JOIN ratings r ON r.id = (
            SELECT id FROM ratings WHERE game_id=g.id
            ORDER BY captured_at DESC LIMIT 1
        )
        LEFT JOIN player_stats pl ON pl.id = (
            SELECT id FROM player_stats WHERE game_id=g.id
            ORDER BY captured_at DESC LIMIT 1
        )
        WHERE g.id IN ({placeholders})
        ORDER BY COALESCE(pl.player_count, 0) DESC, COALESCE(r.score, 0) DESC, g.title
        LIMIT ?
        """,
        [*ids, limit],
    ).fetchall()
    return [_row(r) for r in rows]


def _avg_score(conn: sqlite3.Connection, game_ids: list[int]) -> float | None:
    if not game_ids:
        return None
    placeholders = ",".join("?" * len(game_ids))
    row = conn.execute(
        f"""
        SELECT ROUND(AVG(
            CASE
              WHEN r.max_score IS NOT NULL AND r.max_score > 0 AND ABS(r.max_score - 10) > 0.01
              THEN r.score * 10.0 / r.max_score
              ELSE r.score
            END
        ), 2) AS avg_score
        FROM games g
        JOIN ratings r ON r.id = (
            SELECT id FROM ratings WHERE game_id=g.id
            ORDER BY captured_at DESC LIMIT 1
        )
        WHERE g.id IN ({placeholders}) AND r.score IS NOT NULL
        """,
        game_ids,
    ).fetchone()
    return row["avg_score"] if row else None


def _platforms(conn: sqlite3.Connection, game_ids: list[int]) -> list[dict]:
    if not game_ids:
        return []
    placeholders = ",".join("?" * len(game_ids))
    rows = conn.execute(
        f"""
        SELECT platform, COUNT(*) AS count
        FROM games WHERE id IN ({placeholders})
        GROUP BY platform ORDER BY count DESC
        """,
        game_ids,
    ).fetchall()
    return [_row(r) for r in rows]


def _rarity(count: int, total_games: int) -> str:
    if count <= 0:
        return "空白"
    ratio = count / max(total_games, 1)
    if count == 1 or ratio < 0.05:
        return "稀有"
    if ratio < 0.15:
        return "少见"
    if ratio < 0.35:
        return "常见"
    return "热门"


def tags_overview(
    conn: sqlite3.Connection,
    *,
    tag_type: str | None = None,
    limit: int = 80,
) -> dict[str, Any]:
    game_tags = _game_tag_sets(
        conn,
        tag_types=(tag_type,) if tag_type else ("genre", "tag"),
    )
    counts = _tag_counts(game_tags)
    items = [
        {"tag": tag, "count": c, "normalized": True}
        for tag, c in sorted(counts.items(), key=lambda x: (-x[1], x[0]))
    ][:limit]
    by_type: dict[str, list] = {"genre": [], "tag": [], "category": []}
    # Preserve original type breakdown for UI filters
    if tag_type:
        by_type[tag_type] = items
    else:
        raw = conn.execute(
            """
            SELECT tag, tag_type, COUNT(DISTINCT game_id) AS count
            FROM tags
            WHERE tag_type IN ('genre', 'tag')
            GROUP BY tag, tag_type
            ORDER BY count DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        merged: dict[str, dict] = {}
        for r in raw:
            canon = normalize_tag(r["tag"])
            key = f"{canon}|{r['tag_type']}"
            if key not in merged:
                merged[key] = {
                    "tag": canon,
                    "tag_type": r["tag_type"],
                    "count": 0,
                }
            merged[key]["count"] += int(r["count"])
        typed = sorted(merged.values(), key=lambda x: (-x["count"], x["tag"]))
        for item in typed:
            by_type.setdefault(item["tag_type"], []).append(item)
        items = [
            {"tag": t["tag"], "count": t["count"], "tag_type": t["tag_type"], "normalized": True}
            for t in typed
        ][:limit]

    return {
        "items": items,
        "by_type": by_type,
        "total_distinct": len(counts),
        "game_universe": len(game_tags),
        "source": "SQLite tags (crawl)",
        "as_of": _meta_as_of(conn),
        "note": "标签已做大小写/同义归一（如 RPG / 角色扮演）；仅含库内真实记录",
        "empty": len(counts) == 0,
        "message": (
            None
            if counts
            else "暂无真实标签数据，请先爬取 Steam / Epic / TapTap（勿依赖演示造数）"
        ),
    }


def tag_insight(conn: sqlite3.Connection, tag: str) -> dict[str, Any]:
    canon = normalize_tag(tag)
    game_tags = _game_tag_sets(conn)
    matched = [gid for gid, tags in game_tags.items() if canon in tags]
    total = len(game_tags) or 1
    platforms = _platforms(conn, matched)
    games = _game_summaries(conn, matched, limit=12)
    avg_score = _avg_score(conn, matched)

    price_row = None
    if matched:
        placeholders = ",".join("?" * len(matched))
        price_row = conn.execute(
            f"""
            SELECT
              ROUND(MIN(ps.price), 1) AS min_price,
              ROUND(MAX(ps.price), 1) AS max_price,
              ROUND(AVG(ps.price), 1) AS avg_price
            FROM games g
            JOIN price_snapshots ps ON ps.id = (
                SELECT id FROM price_snapshots WHERE game_id=g.id
                ORDER BY captured_at DESC LIMIT 1
            )
            WHERE g.id IN ({placeholders}) AND ps.is_free = 0 AND ps.price IS NOT NULL
            """,
            matched,
        ).fetchone()

    news = [
        _row(r)
        for r in conn.execute(
            """
            SELECT n.id, n.title, n.platform, n.url, n.published_at, n.captured_at,
                   g.title AS game_title
            FROM news_items n
            LEFT JOIN games g ON g.id = n.game_id
            WHERE n.title LIKE ? COLLATE NOCASE
               OR n.summary LIKE ? COLLATE NOCASE
               OR g.id IN (
                   SELECT game_id FROM tags
                   WHERE lower(tag) = lower(?) OR tag = ?
               )
            ORDER BY COALESCE(n.published_at, n.captured_at) DESC
            LIMIT 10
            """,
            (f"%{canon}%", f"%{canon}%", canon, canon),
        )
    ]

    # Heat trend: player_stats / ratings over time for tagged games
    heat = []
    if matched:
        placeholders = ",".join("?" * len(matched))
        heat = [
            _row(r)
            for r in conn.execute(
                f"""
                SELECT date(pl.captured_at) AS day,
                       ROUND(AVG(pl.player_count), 0) AS avg_players,
                       COUNT(DISTINCT pl.game_id) AS games
                FROM player_stats pl
                WHERE pl.game_id IN ({placeholders})
                GROUP BY date(pl.captured_at)
                ORDER BY day ASC
                LIMIT 90
                """,
                matched,
            )
        ]
        if not heat:
            heat = [
                _row(r)
                for r in conn.execute(
                    f"""
                    SELECT date(r.captured_at) AS day,
                           ROUND(AVG(r.score), 2) AS avg_score,
                           COUNT(DISTINCT r.game_id) AS games
                    FROM ratings r
                    WHERE r.game_id IN ({placeholders})
                    GROUP BY date(r.captured_at)
                    ORDER BY day ASC
                    LIMIT 90
                    """,
                    matched,
                )
            ]

    # Partner tags (co-occur frequently with this tag)
    partners: dict[str, int] = defaultdict(int)
    for gid in matched:
        for t in game_tags.get(gid, set()):
            if t != canon:
                partners[t] += 1
    top_partners = [
        {"tag": t, "count": c}
        for t, c in sorted(partners.items(), key=lambda x: (-x[1], x[0]))[:12]
    ]

    score_dist: list[dict[str, Any]] = []
    price_bands: list[dict[str, Any]] = []
    if matched:
        placeholders = ",".join("?" * len(matched))
        scores = [
            float(r["score"])
            for r in conn.execute(
                f"""
                SELECT r.score FROM ratings r
                JOIN (
                  SELECT game_id, MAX(id) AS mid FROM ratings
                  WHERE game_id IN ({placeholders}) GROUP BY game_id
                ) x ON r.id = x.mid
                WHERE r.score IS NOT NULL
                """,
                matched,
            )
        ]
        for label, lo, hi in (
            ("0-5", 0, 5),
            ("5-7", 5, 7),
            ("7-8", 7, 8),
            ("8-9", 8, 9),
            ("9-10", 9, 10.01),
        ):
            score_dist.append({"bucket": label, "count": sum(1 for s in scores if lo <= s < hi)})

        prices = [
            float(r["price"])
            for r in conn.execute(
                f"""
                SELECT ps.price FROM price_snapshots ps
                JOIN (
                  SELECT game_id, MAX(id) AS mid FROM price_snapshots
                  WHERE game_id IN ({placeholders}) GROUP BY game_id
                ) x ON ps.id = x.mid
                WHERE ps.is_free = 0 AND ps.price IS NOT NULL AND ps.price > 0
                """,
                matched,
            )
        ]
        for label, lo, hi in (
            ("免费/未知", -1, 0),
            ("0-30", 0, 30),
            ("30-60", 30, 60),
            ("60-100", 60, 100),
            ("100+", 100, 1e9),
        ):
            if lo < 0:
                free_n = conn.execute(
                    f"""
                    SELECT COUNT(*) AS c FROM price_snapshots ps
                    JOIN (
                      SELECT game_id, MAX(id) AS mid FROM price_snapshots
                      WHERE game_id IN ({placeholders}) GROUP BY game_id
                    ) x ON ps.id = x.mid
                    WHERE ps.is_free = 1 OR ps.price IS NULL OR ps.price = 0
                    """,
                    matched,
                ).fetchone()["c"]
                price_bands.append({"bucket": label, "count": free_n})
            else:
                price_bands.append(
                    {"bucket": label, "count": sum(1 for p in prices if lo <= p < hi)}
                )

    return {
        "tag": canon,
        "query": tag,
        "game_count": len(matched),
        "share_pct": round(len(matched) / total * 100, 1),
        "platforms": platforms,
        "avg_score": avg_score,
        "price_range": {
            "min": price_row["min_price"] if price_row else None,
            "max": price_row["max_price"] if price_row else None,
            "avg": price_row["avg_price"] if price_row else None,
        },
        "score_distribution": score_dist,
        "price_bands": price_bands,
        "games": games,
        "recent_news": news,
        "heat_trend": heat,
        "top_partners": top_partners,
        "rarity": _rarity(len(matched), total),
        "insufficient": len(matched) < 3,
        "meta": {
            "source": "SQLite tags + ratings + prices",
            "sample_n": len(matched),
            "universe_n": total,
        },
    }


def list_combos(
    conn: sqlite3.Connection,
    *,
    min_count: int = 1,
    limit: int = 40,
) -> dict[str, Any]:
    game_tags = _game_tag_sets(conn, gameplay_only=True)
    pairs = _cooccurrence(game_tags)
    total = len(game_tags) or 1
    items = []
    for (a, b), gids in sorted(pairs.items(), key=lambda x: (-len(x[1]), x[0])):
        count = len(gids)
        if count < min_count:
            continue
        items.append(
            {
                "tags": [a, b],
                "label": f"{a} + {b}",
                "count": count,
                "avg_score": _avg_score(conn, gids),
                "platforms": _platforms(conn, gids),
                "games": _game_summaries(conn, gids, limit=5),
                "rarity": _rarity(count, total),
                "share_pct": round(count / total * 100, 1),
            }
        )
        if len(items) >= limit:
            break
    # Heatmap matrix for top N tags by frequency
    heatmap = combo_heatmap(conn, top_n=12)

    return {
        "combos": items,
        "total_pairs": len(pairs),
        "min_count": min_count,
        "game_universe": total,
        "heatmap": heatmap,
        "insufficient": total < 5 or len(pairs) < 3,
        "meta": {
            "source": "SQLite gameplay tag co-occurrence",
            "sample_n": total,
            "pair_n": len(pairs),
            "junk_filtered": True,
        },
    }


def combo_heatmap(
    conn: sqlite3.Connection,
    *,
    top_n: int = 12,
) -> dict[str, Any]:
    """NxN co-occurrence matrix for the hottest gameplay tags (real DB only)."""
    game_tags = _game_tag_sets(conn, gameplay_only=True)
    counts = _tag_counts(game_tags)
    pairs = _cooccurrence(game_tags)
    labels = [t for t, _ in sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:top_n]]
    matrix: list[list[int]] = []
    cells: list[dict[str, Any]] = []
    for a in labels:
        row: list[int] = []
        for b in labels:
            if a == b:
                val = counts.get(a, 0)
            else:
                val = len(pairs.get(_pair_key(a, b), []))
            row.append(val)
            cells.append({"a": a, "b": b, "count": val})
        matrix.append(row)
    return {
        "labels": labels,
        "matrix": matrix,
        "cells": cells,
        "max": max((c["count"] for c in cells), default=0),
        "sample_n": len(game_tags),
        "insufficient": len(labels) < 3,
    }


def query_combo(conn: sqlite3.Connection, tags: list[str]) -> dict[str, Any]:
    canon = [normalize_tag(t) for t in tags if t and t.strip()]
    # unique preserve order
    seen: set[str] = set()
    canon_u: list[str] = []
    for t in canon:
        if t not in seen:
            seen.add(t)
            canon_u.append(t)
    if len(canon_u) < 2:
        return {
            "tags": canon_u,
            "ok": False,
            "message": "请至少选择 2 个标签",
            "count": 0,
            "games": [],
        }

    game_tags = _game_tag_sets(conn)
    needed = set(canon_u)
    matched = [gid for gid, ts in game_tags.items() if needed.issubset(ts)]
    total = len(game_tags) or 1
    pair_stats = []
    if len(canon_u) == 2:
        pairs = _cooccurrence(game_tags)
        key = _pair_key(canon_u[0], canon_u[1])
        gids = pairs.get(key, [])
        pair_stats = [{"tags": list(key), "count": len(gids)}]
    else:
        for a, b in itertools.combinations(canon_u, 2):
            pairs = _cooccurrence(game_tags)
            key = _pair_key(a, b)
            pair_stats.append({"tags": list(key), "count": len(pairs.get(key, []))})

    score_dist: list[dict[str, Any]] = []
    if matched:
        placeholders = ",".join("?" * len(matched))
        scores = [
            float(r["score"])
            for r in conn.execute(
                f"""
                SELECT r.score FROM ratings r
                JOIN (
                  SELECT game_id, MAX(id) AS mid FROM ratings
                  WHERE game_id IN ({placeholders}) GROUP BY game_id
                ) x ON r.id = x.mid
                WHERE r.score IS NOT NULL
                """,
                matched,
            )
        ]
        for label, lo, hi in (
            ("0-5", 0, 5),
            ("5-7", 5, 7),
            ("7-8", 7, 8),
            ("8-9", 8, 9),
            ("9-10", 9, 10.01),
        ):
            score_dist.append({"bucket": label, "count": sum(1 for s in scores if lo <= s < hi)})

    return {
        "ok": True,
        "tags": canon_u,
        "label": " + ".join(canon_u),
        "count": len(matched),
        "avg_score": _avg_score(conn, matched),
        "platforms": _platforms(conn, matched),
        "games": _game_summaries(conn, matched, limit=15),
        "rarity": _rarity(len(matched), total),
        "share_pct": round(len(matched) / total * 100, 1),
        "pair_breakdown": pair_stats,
        "score_distribution": score_dist,
        "exists": len(matched) > 0,
        "insufficient": len(matched) < 3 and len(matched) > 0,
        "message": (
            f"找到 {len(matched)} 款同时具备「{' + '.join(canon_u)}」的游戏"
            if matched
            else f"库中尚无同时具备「{' + '.join(canon_u)}」的游戏 — 可能是创新空白"
        ),
        "meta": {
            "source": "SQLite real tag intersection",
            "sample_n": len(matched),
            "universe_n": total,
        },
    }


def _combo_has_price(conn: sqlite3.Connection, game_ids: list[int]) -> bool:
    if not game_ids:
        return False
    placeholders = ",".join("?" * len(game_ids))
    row = conn.execute(
        f"""
        SELECT COUNT(*) AS c FROM price_snapshots ps
        WHERE ps.game_id IN ({placeholders})
          AND (ps.is_free = 1 OR (ps.price IS NOT NULL AND ps.price >= 0))
        """,
        game_ids,
    ).fetchone()
    return int(row["c"] or 0) > 0


def opportunities(
    conn: sqlite3.Connection,
    *,
    limit: int = 20,
    min_single: int = 2,
    mode: str = "tracks",
) -> dict[str, Any]:
    """Gameplay-tag opportunities.

    mode=tracks (default, invest): prefer real co-occurrence with scores/prices.
    mode=blank: high single-tag heat + low co-occurrence (still filters junk).
    """
    mode = (mode or "tracks").strip().lower()
    if mode not in {"tracks", "blank"}:
        mode = "tracks"

    # Prefer genres for tracks; include user tags only when gameplay-like
    game_tags = _game_tag_sets(
        conn,
        tag_types=("genre", "tag"),
        gameplay_only=True,
    )
    # Drop games with <2 gameplay tags from pair space but keep counts from all
    counts = _tag_counts(game_tags)
    pairs = _cooccurrence(game_tags)
    total = len(game_tags) or 1

    hot_tags = [
        t
        for t, c in counts.items()
        if c >= min_single and t not in _SOFT_AXIS_TAGS and is_gameplay_tag(t)
    ]
    hot_tags.sort(key=lambda t: counts[t], reverse=True)
    pool = hot_tags[:28]

    opposing = {
        frozenset({"Multiplayer", "Singleplayer"}),
        frozenset({"单人", "多人"}),
        frozenset({"免费", "付费"}),
        frozenset({"Action", "Action & adventure"}),
        frozenset({"Adventure", "Action & adventure"}),
        frozenset({"射击", "FPS"}),
        frozenset({"Shooter", "FPS"}),
        frozenset({"Shooter", "射击"}),
    }

    scored: list[dict[str, Any]] = []
    for a, b in itertools.combinations(pool, 2):
        if frozenset({a, b}) in opposing:
            continue
        key = _pair_key(a, b)
        gids = list(pairs.get(key, []))
        co = len(gids)
        ca, cb = counts[a], counts[b]
        expected = (ca * cb) / total
        heat = (ca + cb) / 2
        scarcity = max(0.0, 1.0 - co / max(expected, 0.5))
        potential = heat * (1.2 if co == 0 else 1.0) * (0.4 + scarcity) - co * 0.8
        if mode == "blank" and potential <= 0 and co > 2:
            continue
        if mode == "tracks" and co < 1:
            # Invest tracks must show real heat; blank pairs handled only in blank mode
            continue

        avg = _avg_score(conn, gids)
        has_price = _combo_has_price(conn, gids)
        rationale = _heuristic_rationale(a, b, ca, cb, co, expected)
        scored.append(
            {
                "tags": [a, b],
                "label": f"{a} + {b}",
                "count": co,
                "tag_a_count": ca,
                "tag_b_count": cb,
                "expected": round(expected, 2),
                "potential_score": round(potential, 2),
                "rarity": _rarity(co, total),
                "share_pct": round(co / total * 100, 1),
                "avg_score": avg,
                "has_price": has_price,
                "platforms": _platforms(conn, gids),
                "games": _game_summaries(
                    conn, gids, limit=8 if mode == "tracks" else 3
                ),
                "rationale": rationale,
            }
        )

    if mode == "tracks":
        # Prefer: has samples + ratings + prices, then higher co-occurrence (real heat).
        # Do NOT prefer tiny high-score niches — that resurfaces「数据还太少」while DB is rich.
        scored.sort(
            key=lambda x: (
                -(1 if int(x["count"]) >= 5 else 0),
                -(1 if x.get("avg_score") is not None else 0),
                -(1 if x.get("has_price") else 0),
                -int(x["count"]),
                -(float(x.get("avg_score") or 0)),
                -float(x["potential_score"]),
                x["label"],
            )
        )
    else:
        scored.sort(key=lambda x: (-x["potential_score"], x["count"], x["label"]))

    # If tracks mode yielded nothing (sparse DB), fall back to real list_combos-style pairs
    if mode == "tracks" and not scored:
        for (a, b), gids in sorted(pairs.items(), key=lambda x: -len(x[1])):
            if a in _SOFT_AXIS_TAGS or b in _SOFT_AXIS_TAGS:
                continue
            if not (is_gameplay_tag(a) and is_gameplay_tag(b)):
                continue
            co = len(gids)
            if co < 1:
                continue
            ca, cb = counts.get(a, 0), counts.get(b, 0)
            expected = (ca * cb) / total if total else 0
            avg = _avg_score(conn, gids)
            scored.append(
                {
                    "tags": [a, b],
                    "label": f"{a} + {b}",
                    "count": co,
                    "tag_a_count": ca,
                    "tag_b_count": cb,
                    "expected": round(expected, 2),
                    "potential_score": round(float(co), 2),
                    "rarity": _rarity(co, total),
                    "share_pct": round(co / total * 100, 1),
                    "avg_score": avg,
                    "has_price": _combo_has_price(conn, gids),
                    "platforms": _platforms(conn, gids),
                    "games": _game_summaries(conn, gids, limit=3),
                    "rationale": _heuristic_rationale(a, b, ca, cb, co, expected),
                }
            )
            if len(scored) >= limit:
                break
        scored.sort(
            key=lambda x: (
                -(1 if x.get("avg_score") is not None else 0),
                -(1 if x.get("has_price") else 0),
                -int(x["count"]),
                x["label"],
            )
        )

    top = scored[:limit]

    # Prefer pairs with sample≥5 when enough exist; fill remainder with smaller ones
    if mode == "tracks" and scored:
        sweet = [x for x in scored if 3 <= int(x["count"]) <= 12]
        dense = [x for x in scored if int(x["count"]) > 12]
        light = [x for x in scored if 1 <= int(x["count"]) < 3]
        mixed: list[dict[str, Any]] = []
        # YC scan mix: opportunity / mid heat first, then crowded context, then sparse
        for bucket, cap in ((sweet, max(6, limit // 2)), (dense, 4), (light, 3)):
            n = 0
            for x in bucket:
                if any(m["label"] == x["label"] for m in mixed):
                    continue
                mixed.append(x)
                n += 1
                if n >= cap or len(mixed) >= limit:
                    break
            if len(mixed) >= limit:
                break
        if len(mixed) >= max(4, limit // 3):
            top = mixed[:limit]
        else:
            strong = [x for x in scored if int(x["count"]) >= 5]
            if len(strong) >= max(3, limit // 2):
                seen = {x["label"] for x in strong[:limit]}
                top = strong[:limit]
                if len(top) < limit:
                    for x in scored:
                        if x["label"] in seen:
                            continue
                        top.append(x)
                        seen.add(x["label"])
                        if len(top) >= limit:
                            break
            else:
                top = scored[:limit]

    llm_note = None
    if os.environ.get("OPENAI_API_KEY") and top:
        llm_note = _try_llm_enhance(top[:5])
        if llm_note and llm_note.get("enhanced"):
            for i, text in enumerate(llm_note["enhanced"]):
                if i < len(top) and text:
                    top[i]["rationale"] = text
                    top[i]["llm_enhanced"] = True

    return {
        "opportunities": top,
        "note": (
            "玩法向标签共现（已过滤平台/功能垃圾标签）。"
            + (
                "排序优先：有样本、有评分、有价格。"
                if mode == "tracks"
                else "启发式：单标签热、共现偏低 → 空白线索。"
            )
        ),
        "llm": llm_note.get("status") if llm_note else "skipped",
        "insufficient": len(game_tags) < 8 or len(pool) < 4,
        "confidence": (
            "低（样本不足，仅作线索）"
            if len(game_tags) < 8 or len(pool) < 4
            else "中（库内共现启发式）"
            if len(game_tags) < 40
            else "较高（样本较充足，仍非市场预测）"
        ),
        "meta": {
            "source": "SQLite gameplay co-occurrence",
            "sample_n": total,
            "hot_pool_n": len(pool),
            "min_single": min_single,
            "mode": mode,
            "junk_filtered": True,
        },
    }


def _build_multi_combo_item(
    conn: sqlite3.Connection,
    combo_tags: tuple[str, ...],
    gids: list[int],
    *,
    total: int,
    size: int,
) -> dict[str, Any]:
    tags_list = list(combo_tags)
    count = len(gids)
    label = " + ".join(tags_list)
    games = _game_summaries(conn, gids, limit=5)
    price_bands = _price_bands(conn, gids)
    return {
        "tags": tags_list,
        "label": label,
        "size": size,
        "game_count": count,
        "count": count,
        "avg_score": _avg_score(conn, gids),
        "price_band": _dominant_price_band(conn, gids),
        "price_bands": price_bands,
        "sample_games": games,
        "games": games,
        "platforms": _platforms(conn, gids),
        "confidence": _multi_confidence(count, total),
        "rarity": _rarity(count, total),
        "share_pct": round(count / total * 100, 1),
        "insufficient": count < 3,
        "rationale": _multi_rationale(tags_list, count, total),
    }


def list_multi_combos(
    conn: sqlite3.Connection,
    *,
    size: int = 3,
    min_count: int = 1,
    limit: int = 20,
) -> dict[str, Any]:
    """Rank n-tag combos (size=3 or 4) by co-occurrence count."""
    if size not in (3, 4):
        size = 3
    game_tags = _game_tag_sets(conn, gameplay_only=True)
    combos = _multi_cooccurrence(game_tags, size)
    total = len(game_tags) or 1

    items: list[dict[str, Any]] = []
    for combo_tags, gids in sorted(combos.items(), key=lambda x: (-len(x[1]), x[0])):
        if len(gids) < min_count:
            continue
        items.append(
            _build_multi_combo_item(conn, combo_tags, gids, total=total, size=size)
        )
        if len(items) >= limit:
            break

    scarce = multi_opportunities(conn, size=size, limit=10)

    return {
        "combos": items,
        "size": size,
        "total_combos": len(combos),
        "min_count": min_count,
        "game_universe": total,
        "top_hot": items[:10],
        "top_scarce": scarce.get("opportunities", [])[:10],
        "insufficient": total < 5 or len(combos) < 1,
        "confidence": (
            "低（样本不足，仅作线索）"
            if total < 8
            else "中（库内共现启发式）"
            if total < 40
            else "较高（样本较充足，仍非市场预测）"
        ),
        "meta": {
            "source": f"SQLite {size}-tag gameplay co-occurrence",
            "sample_n": total,
            "combo_n": len(combos),
            "junk_filtered": True,
        },
    }


def query_multi_combo(conn: sqlite3.Connection, tags: list[str]) -> dict[str, Any]:
    """Query a specific 3+ tag combination."""
    canon = [normalize_tag(t) for t in tags if t and t.strip()]
    seen: set[str] = set()
    canon_u: list[str] = []
    for t in canon:
        if t not in seen:
            seen.add(t)
            canon_u.append(t)
    if len(canon_u) < 3:
        return {
            "ok": False,
            "tags": canon_u,
            "message": "请至少选择 3 个标签",
            "game_count": 0,
            "count": 0,
            "games": [],
            "sample_games": [],
        }

    base = query_combo(conn, canon_u)
    matched_ids = [
        gid
        for gid, ts in _game_tag_sets(conn, gameplay_only=True).items()
        if set(canon_u).issubset(ts)
    ]
    total = len(_game_tag_sets(conn, gameplay_only=True)) or 1
    count = len(matched_ids)
    games = _game_summaries(conn, matched_ids, limit=15)
    price_bands = _price_bands(conn, matched_ids)

    return {
        **base,
        "ok": True,
        "size": len(canon_u),
        "game_count": count,
        "count": count,
        "price_band": _dominant_price_band(conn, matched_ids),
        "price_bands": price_bands,
        "sample_games": games,
        "games": games,
        "confidence": _multi_confidence(count, total),
        "rationale": _multi_rationale(canon_u, count, total),
        "insufficient": count < 3 and count > 0,
        "meta": {
            "source": "SQLite real multi-tag intersection",
            "sample_n": count,
            "universe_n": total,
        },
    }


def multi_opportunities(
    conn: sqlite3.Connection,
    *,
    size: int = 3,
    limit: int = 10,
    min_single: int = 3,
) -> dict[str, Any]:
    """Scarce n-tag opportunities: hot singles, low n-gram co-occurrence."""
    if size not in (3, 4):
        size = 3
    game_tags = _game_tag_sets(conn, gameplay_only=True)
    counts = _tag_counts(game_tags)
    combos = _multi_cooccurrence(game_tags, size)
    total = len(game_tags) or 1

    hot_tags = [
        t
        for t, c in counts.items()
        if c >= min_single and t not in _SOFT_AXIS_TAGS and is_gameplay_tag(t)
    ]
    hot_tags.sort(key=lambda t: counts[t], reverse=True)
    pool = hot_tags[:24]

    scored: list[dict[str, Any]] = []
    for combo_tags in itertools.combinations(pool, size):
        key = tuple(sorted(combo_tags))
        gids = list(combos.get(key, []))
        co = len(gids)
        tag_counts = [counts[t] for t in combo_tags]
        expected = total
        for tc in tag_counts:
            expected *= tc / max(total, 1)
        heat = sum(tag_counts) / size
        scarcity = max(0.0, 1.0 - co / max(expected, 0.5))
        potential = heat * (1.2 if co == 0 else 1.0) * (0.4 + scarcity) - co * 0.6
        if co > max(heat * 0.35, 8):
            continue

        item = _build_multi_combo_item(conn, key, gids, total=total, size=size)
        item.update(
            {
                "tag_counts": {t: counts[t] for t in combo_tags},
                "expected": round(expected, 2),
                "potential_score": round(potential, 2),
                "rationale": (
                    f"「{' + '.join(combo_tags)}」各标签热（"
                    f"{' / '.join(str(counts[t]) for t in combo_tags)} 款），"
                    f"但 {size} 元共现仅 {co} 款"
                    f"{f'，低于独立预期 {expected:.1f}' if expected > 0.5 else ''}"
                    f" — 差异化空间。"
                ),
            }
        )
        scored.append(item)

    scored.sort(key=lambda x: (-x["potential_score"], x["count"], x["label"]))

    return {
        "opportunities": scored[:limit],
        "size": size,
        "note": f"{size} 标签共现启发式：单标签热、多元共现低 → 空白线索。",
        "insufficient": len(game_tags) < 8 or len(pool) < size + 2,
        "confidence": (
            "低（样本不足，仅作线索）"
            if len(game_tags) < 8 or len(pool) < size + 2
            else "中（库内共现启发式）"
        ),
        "meta": {
            "source": f"SQLite {size}-tag scarcity heuristic",
            "sample_n": total,
            "hot_pool_n": len(pool),
            "min_single": min_single,
            "junk_filtered": True,
        },
    }


def _heuristic_rationale(a: str, b: str, ca: int, cb: int, co: int, expected: float) -> str:
    if co == 0:
        return (
            f"「{a}」与「{b}」各自有 {ca}/{cb} 款相关游戏，但库中尚无共现，"
            f"预期约 {expected:.1f} 款 — 属于可探索的空白组合。"
        )
    if co < expected * 0.5:
        return (
            f"「{a}」({ca}) 与「{b}」({cb}) 共现仅 {co} 款，低于独立预期 {expected:.1f}，"
            f"存在差异化空间；可借鉴各自爆款机制做交叉创新。"
        )
    return (
        f"「{a} + {b}」已有 {co} 款共现，热度仍可观；"
        f"建议在叙事、受众或商业化上做细分差异，而非纯玩法堆叠。"
    )


def _try_llm_enhance(items: list[dict]) -> dict[str, Any]:
    """Optional OpenAI polish; fail open to heuristics."""
    try:
        from urllib import request
        import json

        api_key = os.environ["OPENAI_API_KEY"]
        base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        prompt_lines = [
            "你是游戏策划顾问。用一句中文（≤60字）说明为何该玩法组合有创新潜力：",
        ]
        for it in items:
            prompt_lines.append(
                f"- {it['label']}（共现{it['count']}，潜力{it['potential_score']}）"
            )
        body = json.dumps(
            {
                "model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
                "messages": [
                    {"role": "system", "content": "只输出 JSON 数组，元素为字符串理由。"},
                    {"role": "user", "content": "\n".join(prompt_lines)},
                ],
                "temperature": 0.7,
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
        with request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        # Extract JSON array
        start = content.find("[")
        end = content.rfind("]")
        if start >= 0 and end > start:
            enhanced = json.loads(content[start : end + 1])
            if isinstance(enhanced, list):
                return {"status": "ok", "enhanced": [str(x) for x in enhanced]}
        return {"status": "parse_failed"}
    except Exception as exc:  # noqa: BLE001 — fail open
        return {"status": f"unavailable: {exc}"}


def list_ideas(conn: sqlite3.Connection) -> dict[str, Any]:
    ensure_combo_schema(conn)
    rows = conn.execute(
        """
        SELECT id, title, tags_csv, rationale, source, score_hint, created_at, updated_at
        FROM combo_ideas
        ORDER BY updated_at DESC, id DESC
        """
    ).fetchall()
    items = []
    for r in rows:
        item = _row(r)
        item["tags"] = [normalize_tag(t) for t in (item["tags_csv"] or "").split(",") if t.strip()]
        items.append(item)
    return {"ideas": items}


def create_idea(
    conn: sqlite3.Connection,
    *,
    title: str,
    tags: list[str],
    rationale: str | None = None,
    source: str = "user",
    score_hint: float | None = None,
) -> dict[str, Any]:
    ensure_combo_schema(conn)
    canon = [normalize_tag(t) for t in tags if t and str(t).strip()]
    if len(canon) < 2:
        raise ValueError("至少需要 2 个标签")
    title = (title or "").strip() or (" + ".join(canon))
    cur = conn.execute(
        """
        INSERT INTO combo_ideas (title, tags_csv, rationale, source, score_hint)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            title,
            ",".join(canon),
            rationale,
            source or "user",
            score_hint,
        ),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM combo_ideas WHERE id=?", (cur.lastrowid,)
    ).fetchone()
    item = _row(row)
    item["tags"] = canon
    return {"ok": True, "idea": item}


def delete_idea(conn: sqlite3.Connection, idea_id: int) -> dict[str, Any]:
    ensure_combo_schema(conn)
    cur = conn.execute("DELETE FROM combo_ideas WHERE id=?", (idea_id,))
    conn.commit()
    if cur.rowcount == 0:
        raise KeyError(idea_id)
    return {"ok": True, "deleted_id": idea_id}
