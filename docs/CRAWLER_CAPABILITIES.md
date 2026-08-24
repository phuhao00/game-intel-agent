# 爬虫能力说明（基于仓库真实代码）

> 来源：`crawler/`、`api/crawl_service.py`、`db/schema.sql`、`docs/PLATFORM_RESEARCH.md`、`README.md`  
> 磁盘上实际 spider 文件：`crawler/spiders/{steam,epic,taptap,gog,xbox,psn,itch}_spider.py`（无根目录 `spiders/`）

---

## 1. 总览

| 项目 | 说明 |
|------|------|
| 技术栈 | **Scrapy ≥2.13**（`async def start()`）+ **scrapy-playwright**（TapTap WAF 回退）+ **SQLite Pipeline** |
| 已实现平台 | **Steam**、**Epic**、**TapTap**、**GOG**、**Xbox**、**PlayStation (psn)**、**itch.io** |
| 辅助 spider | **steam_news**（RSS 新闻，仅 CLI；不在 Dashboard/API「立即更新」默认任务内） |
| 数据库 | 默认 `data/game_intel.db`，环境变量 `GAME_INTEL_DB` 可覆盖 |
| 核心原则 | **禁止造数**；空库提示先爬取；仅 `FORCE_DEMO_SEED=1` 才允许演示 seed |

---

## 2. 平台与可爬字段

### 2.1 Steam（`scrapy crawl steam`）

| 项 | 内容 |
|----|------|
| 技术 | Scrapy HTTP → **公开 JSON API**（一般不需 Playwright） |
| 模式 `-a mode=` | `apps`（默认，按 app_ids）· `featured`（特色分类拉 ID）· `search` / 带 `search_term` |
| 主要参数 | `app_ids`（逗号分隔）、`max_apps`（featured 上限，默认 36）、`search_term` |

**请求入口**

| 用途 | URL |
|------|-----|
| 特色分类 | `GET store.steampowered.com/api/featuredcategories/?cc=cn&l=schinese` |
| 搜索 | `GET store.steampowered.com/api/storesearch/?term=…&l=schinese&cc=cn` |
| 详情 | `GET store.steampowered.com/api/appdetails?appids={id}&cc=cn&l=schinese` |
| 评价摘要 | `GET store.steampowered.com/appreviews/{id}?json=1&filter=summary&…` |
| 在线人数 | `GET api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid={id}` |

**产出字段 → Item → 表**

| 数据 | 字段 | Item | 表 |
|------|------|------|-----|
| 游戏 | title、developer、publisher、release_date、description、cover、store_url、genres、categories、tags（genres∪categories） | `GameItem` | `games` + `tags` |
| 价格 | price / original_price / discount_pct / currency / is_free | `PriceSnapshotItem` | `price_snapshots` |
| 评分 | review_score、total_reviews、review_score_desc（max_score=10） | `RatingItem` | `ratings` |
| 在线 | player_count | `PlayerStatItem` | `player_stats` |
| 新闻 | **主 spider 不爬**；见下方 `steam_news` | — | — |

**频率**：spider `DOWNLOAD_DELAY=1.5`，`CONCURRENT_REQUESTS_PER_DOMAIN=1`；全局 Autothrottle（见 settings）。

**SteamDB 说明**：SteamDB（steamdb.info）为第三方站点，无稳定公开 API，且 robots/ToS 限制较多。本仓库 **不爬 SteamDB**，Steam 数据来自 **Steam 商店官方 JSON API**（appdetails / featuredcategories / storesearch / appreviews / 在线人数）。若需 SteamDB 特有字段（历史低价、包体大小趋势等），需单独评估合规数据源或人工导入。

---

### 2.2 Steam 新闻辅助（`scrapy crawl steam_news`）

| 项 | 内容 |
|----|------|
| 技术 | Scrapy + **feedparser** 解析官方 RSS |
| 入口 | `GET store.steampowered.com/feeds/news/app/{app_id}/?cc=CN&l=schinese` |
| 参数 | `-a app_id=730`（默认） |
| 字段 | title、url、summary、published_at → `NewsItem` → `news_items` |
| 触发 | **仅 CLI**；`api/crawl_service.py` 的 `PLATFORMS` **不含** `steam_news` |

---

### 2.3 Epic（`scrapy crawl epic`）

| 项 | 内容 |
|----|------|
| 技术 | Scrapy → **公开 REST + GraphQL**（无 Key，不需 Playwright） |
| 模式 `-a mode=` | `free` · `search` · `free_and_search`（默认）· `sale` · `free_search` |
| 参数 | `keywords`、`start`（offset）、`count`（默认 40） |

**请求入口**

| 用途 | URL |
|------|-----|
| 限免/促销 | `GET store-site-backend-static.ak.epicgames.com/freeGamesPromotions?locale=zh-CN&country=CN` |
| 目录搜索 | `POST graphql.epicgames.com/graphql`（operation: `searchStore`） |

**产出字段**

| 数据 | 字段 | 表 |
|------|------|-----|
| 游戏 | title、`platform_id=namespace:offer_id`、slug、developer、publisher、release_date、description、cover、store_url、categories（path）、genres（由 path 派生）、tags | `games` + `tags` |
| 价格 | discount/original、currency、is_free（折扣价为 0 且原价>0） | `price_snapshots` |
| 评分 / 在线 / 排行 / 新闻 | **未实现** | — |

**频率**：spider `DOWNLOAD_DELAY=1`。

---

### 2.4 TapTap（`scrapy crawl taptap`）

| 项 | 内容 |
|----|------|
| 技术 | Scrapy → **webapiv2 排行榜 API**；失败时 **Playwright** 预热 `/top/download` 再 `page.request`；详情用 **HTML + ld+json** |
| 模式 | `rankings`（默认）· `detail`（单 app 详情页） |
| 参数 | `category`（见下表）、`limit`（默认 50，API 侧 cap 50）、`fetch_details`（默认开）、`app_id`（detail） |

**排行榜 `type_name`（代码常量）**

| category | 含义 |
|----------|------|
| `hot` | 热门榜 |
| `played` | 热玩榜 |
| `reserve` | 预约榜 |
| `sell` | 热卖榜 |
| `new` | 新品榜 |
| `exclusive` | 独家榜 |

**请求入口**

| 用途 | URL |
|------|-----|
| 排行榜 API | `GET www.taptap.cn/webapiv2/app-top/v2/hits?platform=android&type_name={cat}&from=0&limit=…&X-UA=…` |
| Playwright 预热 | `GET www.taptap.cn/top/download` |
| 详情（合规） | `GET www.taptap.cn/app/{id}` → `application/ld+json`（`@type=VideoGame`） |

**产出字段**

| 数据 | 字段 | 表 |
|------|------|-----|
| 排行 | rank、title、score；extra：board_name、review_count、hits_total、reserve_count、fans_count、tags | `rankings` |
| 游戏 | title、slug、description、cover、store_url、tags/genres（排行 tags；详情 genres） | `games` + `tags` |
| 评分 | score、max_score、review_count（来源 ranking API 或 ldjson） | `ratings` |
| 价格 | `taptap_current`、discount_rate（有则写入） | `price_snapshots` |
| 在线 / 新闻 | **未实现** | — |

**频率**：spider `DOWNLOAD_DELAY=3`；spider 内 **`ROBOTSTXT_OBEY=False`**（因 robots 禁止 `/webapiv2/`）。详情补全仅前 `min(limit, 25)` 款。

---

### 2.5 GOG（`scrapy crawl gog`）

| 项 | 内容 |
|----|------|
| 技术 | Scrapy → `catalog.gog.com/v1/catalog` 公开 JSON |
| 参数 | `limit`（≤48）、`pages`、`country`、`locale`、`currency` |
| 产出 | `GameItem` + `PriceSnapshotItem` + `RatingItem`（reviewsRating/10） |

### 2.6 Xbox（`scrapy crawl xbox`）

| 项 | 内容 |
|----|------|
| 技术 | Game Pass SIGLS（US 拉 ID）+ displaycatalog（可 CN 元数据/价格） |
| 参数 | `limit`、`market`、`language`、`big_ids`（可选直传） |
| 产出 | 游戏 / 价格 / 评分（若有 AverageRating） |

### 2.7 PlayStation（`scrapy crawl psn`）

| 项 | 内容 |
|----|------|
| 技术 | chihiro container JSON（精简版；不做 GraphQL 签名逆向） |
| 模式 | `new` → NEWTHISMONTH；其他 → ALLGAMES |
| 产出 | 游戏；详情成功时价格+星评。部分单品返回 204 → 仅元数据 |

### 2.8 itch.io（`scrapy crawl itch`）

| 项 | 内容 |
|----|------|
| 技术 | 官方 RSS（featured / new / top-rated.xml） |
| 产出 | `GameItem` + `NewsItem`；无公开目录价 API |
| 注意 | 部分网络超时；失败不造假 |

---

## 3. 全局 Scrapy 设置（`crawler/settings.py`）

| 配置 | 值 | 作用 |
|------|-----|------|
| `ROBOTSTXT_OBEY` | `True`（全局；TapTap spider 覆盖为 False） | 遵守 robots |
| `DOWNLOAD_DELAY` | `2` | 默认间隔 |
| `CONCURRENT_REQUESTS_PER_DOMAIN` | `1` | 同域串行 |
| `AUTOTHROTTLE_*` | 启始 2s，最大 30s | 自适应限速 |
| Playwright | Chromium headless | TapTap WAF 回退 |
| 区域默认 | Steam `cc=cn` / `l=schinese`；Epic `CN` / `zh-CN` | |
| `TAPTAP_XUA` | 内置 WebApp 形态字符串 | 排行榜必填 |

---

## 4. 数据如何入库

Pipeline：`NormalizePipeline` → `SqlitePipeline`（`crawler/pipelines.py`）。启动时执行 `db/schema.sql`。

| Item | 表 | 写入策略 / 键 |
|------|-----|----------------|
| `GameItem` | `games` | **Upsert** `UNIQUE(platform, platform_id)` |
| （同次） | `tags` | `INSERT OR IGNORE` `UNIQUE(game_id, tag, tag_type)`；`tag_type` ∈ tag/genre/category |
| `PriceSnapshotItem` | `price_snapshots` | **追加 INSERT**（需已有 game；否则 DropItem） |
| `RatingItem` | `ratings` | **追加 INSERT** |
| `PlayerStatItem` | `player_stats` | **追加 INSERT**（Steam 瞬时在线） |
| `NewsItem` | `news_items` | 有 url：**按 url 更新/插入**；无 url：按 `(platform, platform_id, title)` |
| `RankingItem` | `rankings` | **追加 INSERT**（每次爬取新快照，便于名次变化） |

依赖顺序：价格/评分/在线/排行关联前需先有对应 `games` 行（排行可 `game_id` 为空，但本 spider 会先 yield GameItem）。

跨平台表 `game_links`、用户表 `combo_ideas` **不是**爬虫写入目标。

---

## 5. 如何手动触发

### 5.1 CLI（Scrapy）

```bash
# 仓库根目录；需 scrapy.cfg → crawler.settings
scrapy crawl steam -a mode=featured -a max_apps=36
scrapy crawl steam -a mode=apps -a app_ids=730,570
scrapy crawl steam -a mode=search -a search_term=rpg
scrapy crawl steam_news -a app_id=730

scrapy crawl epic -a mode=free_and_search -a count=40
scrapy crawl epic -a mode=free
scrapy crawl epic -a mode=sale -a count=20

scrapy crawl taptap -a category=hot -a limit=40 -a fetch_details=1
scrapy crawl taptap -a mode=detail -a app_id=12345
```

### 5.2 Dashboard「立即更新」

侧栏按钮 → `POST /api/crawl`（异步）→ `crawl_service` 用 **线程池并行** 跑多平台 scrapy（默认并发 3）。

默认任务（`api/crawl_service.py` → `SPIDER_ARGS`）：

| 平台 | 参数 |
|------|------|
| steam | `mode=featured`，`max_apps=90`，多 genre storesearch，热门 `app_ids` 种子 |
| epic | `mode=free_and_search`，`count=80` |
| taptap | `mode=rankings`，`category=all`，`limit=60`，`fetch_details=1` |
| gog | `mode=catalog`，`limit=48`，`pages=2` |
| xbox | `mode=gamepass`，`limit=80` |
| psn | `mode=all`（new+top/featured），`limit=40` |
| itch | `mode=all`（featured/new/top/free RSS），`limit=50` |

### 5.3 高并发配置

| 环境变量 | 默认 | 说明 |
|----------|------|------|
| `CRAWL_MAX_CONCURRENCY` | **3** | 同时跑几个平台（1–8）。升高会缩短墙钟时间，但更容易 429 / SQLite 锁 |
| `STEAM_DOWNLOAD_DELAY` | 1.5 | Steam 单域延迟（宜保守） |
| `EPIC_DOWNLOAD_DELAY` / `GOG_DOWNLOAD_DELAY` | 1 / 0.8 | 可略快 |
| `PSN_DOWNLOAD_DELAY` / `ITCH_DOWNLOAD_DELAY` | 1.0 / 1.2 | — |
| `DOWNLOAD_DELAY` | 2 | 全局默认 |
| `HTTPS_PROXY` / `ITCH_FEED_BASE` | — | itch.io 国内常超时，需代理或镜像前缀 |

```bash
# 调整并发（持久化到 data/crawl_config.json）
curl -X PUT "http://127.0.0.1:8787/api/crawl/schedule" \
  -H "Content-Type: application/json" \
  -d '{"max_concurrency":4,"interval_minutes":360,"enabled":true}'
```

状态：`GET /api/crawl/status` → `current_job.results.<platform>.status` 为 `queued|running|done|failed`；一侧失败不影响其他平台。

### 5.4 API

```bash
# 全平台（默认异步，并行）
curl -X POST "http://127.0.0.1:8787/api/crawl"

# 单平台
curl -X POST "http://127.0.0.1:8787/api/crawl/psn"
curl -X POST "http://127.0.0.1:8787/api/crawl/itch"
curl -X POST "http://127.0.0.1:8787/api/crawl/steam?wait=true"
```

排行查询：

```bash
curl "http://127.0.0.1:8787/api/rankings?platform=psn&category=featured"
curl "http://127.0.0.1:8787/api/rankings?platform=steam&category=featured"
curl "http://127.0.0.1:8787/api/rankings?platform=itch&category=featured"
```

「精选」统一 category id = **`featured`**（Steam Spotlights+畅销补足 / PSN TOPGAMES / itch featured RSS）。
curl -X POST "http://127.0.0.1:8787/api/crawl?wait=true"
curl -X POST "http://127.0.0.1:8787/api/crawl?platforms=steam,epic"

# 单平台
curl -X POST "http://127.0.0.1:8787/api/crawl/steam?wait=true"

# 状态 / 改定时
curl "http://127.0.0.1:8787/api/crawl/status"
curl -X PUT "http://127.0.0.1:8787/api/crawl/schedule" \
  -H "Content-Type: application/json" \
  -d '{"enabled":true,"interval_minutes":360}'
```

并发：已有任务 `queued|running` 时返回 **409**「已有爬虫任务在运行」。

---

## 6. 定时如何配置

| 方式 | 说明 |
|------|------|
| 启动时机 | FastAPI lifespan 调用 `crawl_service.start_scheduler()`（需 `apscheduler`） |
| 环境变量 | `CRAWL_SCHEDULE_ENABLED`（默认开）、`CRAWL_INTERVAL_MINUTES`（默认 **360**，最小 **5**） |
| 持久化 | `data/crawl_config.json`（API PUT 可改）；状态 `data/crawl_status.json` |
| 行为 | APScheduler interval；`max_instances=1`；触发与手动相同全平台任务 |
| 超时 | `CRAWL_TIMEOUT_SECONDS` 默认 900（单平台 scrapy 子进程） |
| 并发 | `CRAWL_MAX_CONCURRENCY` 默认 3；定时任务同样并行 |
| 开发假爬 | `CRAWL_USE_MOCK=1` 跳过真爬，仅写 mock 标记行（勿当生产） |

---

## 7. 能力矩阵（一眼对照）

| 能力 | Steam | Epic | TapTap | steam_news |
|------|:-----:|:----:|:------:|:----------:|
| 游戏元数据 | ✅ | ✅ | ✅ | — |
| 价格/折扣/限免 | ✅ | ✅ | △（有 price 才写） | — |
| 评分/评价数 | ✅ | ❌ | ✅ | — |
| 标签/类型 | ✅ | ✅（category 派生） | ✅ | — |
| 在线人数 | ✅ | ❌ | ❌ | — |
| 排行榜 | ❌ | ❌ | ✅ | — |
| 新闻 | ❌（主） | ❌ | ❌ | ✅ RSS |
| Playwright | 否 | 否 | WAF 回退 | 否 |
| Dashboard 默认更新 | ✅ | ✅ | ✅ | ❌ |

---

## 8. 当前限制与合规注意

1. **仅三平台**；无其它商店 spider 文件。`steam_news` 需单独 CLI。
2. **Steam**：非官方 Store API，约 1 req/2s 级限速，易 429/403；请保持 DELAY / Autothrottle，勿大批量并发。
3. **Epic**：公开 GraphQL，schema 可能变更；无评分/在线。
4. **TapTap**：`robots.txt` **Disallow `/webapiv2/`**；代码为排行榜关闭 ROBOTSTXT_OBEY，生产宜优先 `/app/` ld+json、控制频率；X-UA 必填；WAF 可能拦机房 IP。
5. **快照表不 upsert**：价格/评分/在线/排行每次追加，库会增长。
6. **价格/评分依赖 games**：若详情失败，后续 Item 可能被 Drop。
7. **禁止造数**：默认不 seed；网络失败如实报错，不用假数据冒充成功。
8. **跨平台比价**：依赖后续 `game_links` / 标题匹配，爬虫本身不自动打通三端同一游戏。
9. 使用前请自行确认各平台服务条款与当地法规；本说明仅描述仓库实现，不构成爬取授权建议。

---

## 9. 相关文件索引

| 路径 | 作用 |
|------|------|
| `crawler/spiders/steam_spider.py` | Steam + steam_news |
| `crawler/spiders/epic_spider.py` | Epic |
| `crawler/spiders/taptap_spider.py` | TapTap |
| `crawler/items.py` | Item 定义 |
| `crawler/pipelines.py` | 规范化 + SQLite |
| `crawler/settings.py` | 全局限速 / Playwright / 区域 |
| `api/crawl_service.py` | 任务编排、默认参数、定时 |
| `api/main.py` | `/api/crawl*` |
| `db/schema.sql` | 表结构 |
| `docs/PLATFORM_RESEARCH.md` | 端点调研与合规背景 |
