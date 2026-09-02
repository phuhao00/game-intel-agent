# Game Intel Agent

多平台游戏情报采集系统：**Steam** · **Epic** · **TapTap** · **GOG** · **Xbox** · **PlayStation** · **itch.io**

技术栈：Scrapy + Playwright + SQLite + MCP + **FastAPI / React Dashboard**

> **核心原则：禁止造数。** 默认不写入演示假游戏 / 假标签。空库时界面会提示「暂无真实数据，请先爬取」。仅当显式设置 `FORCE_DEMO_SEED=1` 时才允许 seed/enrich 演示数据。

## 日常怎么用（YC / 设计者一页纸）

1. **启动**：终端 A `python -m api.main`，终端 B `cd dashboard && npm run dev` → 打开 http://127.0.0.1:5173  
2. **拉真数据**：侧栏点 **「立即更新」**（多平台并行）。看侧栏色块：绿=成功、红=失败、蓝闪=进行中。  
3. **itch 失败**：国内常超时 — 设 `HTTPS_PROXY`/`HTTP_PROXY` 后再更新；侧栏会提示。  
4. **投资机会**：看「今日结论」→ 点开赛道看代表作 → 可跳「排行 / 目录 / 类型实验室 / 买量」。注意页顶 **上次爬取时间** 与样本提示。  
5. **类型实验室**：选玩法标签做共现 / 空白机会；标签稀疏就多爬，不要造假数。  
6. **买量情报**：填品类标签拿渠道推荐；可从投资赛道一键带 `?tags=` 过来。  
7. **数据脏了**：数据管理 → **清理垃圾标签**（家庭共享 / 云存档 / Steam 成就等），启动 API 时也会自动清一次。  
8. **原则**：界面空态 = 真的没数据；永远不要靠 Seed 造演示游戏（除非显式 `FORCE_DEMO_SEED=1`）。

---

## 快速开始

```bash
pip install -r requirements.txt
playwright install chromium

# 初始化数据库并爬取真实数据（写入 data/game_intel.db）
scrapy crawl steam -a mode=featured -a max_apps=90
scrapy crawl epic -a mode=free_and_search -a count=80
scrapy crawl taptap -a category=all -a limit=60 -a fetch_details=1
scrapy crawl gog -a limit=48 -a pages=2
scrapy crawl xbox -a limit=80
scrapy crawl psn -a mode=all -a limit=40 -a fetch_details=1
scrapy crawl itch -a mode=all -a limit=50

# 启动 MCP Server（可选）
python -m game_intel_mcp.server
```

## 数据入库说明

| 项目 | 说明 |
|------|------|
| SQLite 路径 | 默认 `data/game_intel.db`，可用环境变量 `GAME_INTEL_DB` 覆盖 |
| Scrapy Pipeline | `crawler/pipelines.py` 的 `SqlitePipeline` **会真正入库** |
| 去重 | `games` 按 `(platform, platform_id)` upsert；资讯按 `url` 更新 |
| Dashboard / API | 与爬虫共用同一数据库 |
| Seed / Enrich | **默认关闭**；仅 `FORCE_DEMO_SEED=1` 时可写入演示数据 |

首次只开 Dashboard、未跑过爬虫时：**不会**自动填假游戏，请点侧栏「立即更新」。

> 注意：本项目适配 **Scrapy ≥2.13 / 2.18**（使用 `async def start()`）。请 `pip install -r requirements.txt` 后再爬取。

### 快速验证

```bash
# 1) 真爬 Steam 特色列表 + 热门 app 并入库
python -m scrapy crawl steam -a mode=featured -a max_apps=20

# 2) 启动 API 后触发更新并读库
python -m api.main
# 另开终端：
curl -X POST "http://127.0.0.1:8787/api/crawl?wait=true"
curl "http://127.0.0.1:8787/api/games?limit=10"
curl "http://127.0.0.1:8787/api/invest/dashboard"
curl "http://127.0.0.1:8787/api/health"
```

网络失败时 API/爬虫会如实报错，**不会**用假数据冒充成功。

## 可视化看板（Dashboard）

### 1. 安装依赖

```bash
pip install -r requirements.txt

cd dashboard
npm install
cd ..
```

### 2. 启动 API（终端 A）

```bash
python -m api.main
# → http://127.0.0.1:8787  （交互文档：/docs）
```

### 3. 启动前端（终端 B）

```bash
cd dashboard
npm run dev
# → http://127.0.0.1:5173
```

生产构建：

```bash
cd dashboard
npm run build
npm run preview
```

### 环境变量

| 变量 | 默认 | 说明 |
|------|------|------|
| `GAME_INTEL_DB` | `data/game_intel.db` | SQLite 路径（爬虫/API 共用） |
| `CRAWL_INTERVAL_MINUTES` | `360` | 定时爬取间隔（分钟，最小 5） |
| `CRAWL_SCHEDULE_ENABLED` | `1` | 是否启用定时 |
| `CRAWL_USE_MOCK` | 关闭 | 设为 `1` 时跳过真爬（开发用，勿当生产） |
| `CRAWL_TIMEOUT_SECONDS` | `600` | 单平台 scrapy 超时 |
| `CRAWL_PLATFORM_RETRIES` | `1` | 单平台失败后额外重试次数；itch 无代理时跳过重试 |
| `UA_NEWS_INTERVAL_HOURS` | `6` | 买量资讯 RSS 定时刷新间隔（小时） |
| `UA_NEWS_SCHEDULE_ENABLED` | `1` | 是否启用买量资讯定时任务 |
| `UA_NEWS_TIMEOUT_SECONDS` | `300` | 买量资讯 spider 超时 |
| `FORCE_DEMO_SEED` | **关闭** | 设为 `1` 才允许演示 seed/enrich；默认禁止造数 |
| `OPENAI_API_KEY` | 无 | 可选：类型实验室机会文案 / 投资看板品类 Thesis 增强 |

### 主动更新（真实数据）

**Dashboard**：左侧栏「立即更新」→ **多平台并行** Scrapy（默认并发 3，`CRAWL_MAX_CONCURRENCY` 可调），成功后自动刷新图表。

**API**：

```bash
curl -X POST "http://127.0.0.1:8787/api/crawl"
curl -X POST "http://127.0.0.1:8787/api/crawl/psn"
curl -X POST "http://127.0.0.1:8787/api/crawl/itch"
curl -X POST "http://127.0.0.1:8787/api/crawl/steam?wait=true"
curl "http://127.0.0.1:8787/api/crawl/status"
```

一次「立即更新」默认任务（`api/crawl_service.py`）：

- **Steam**：`mode=featured` + 多 genre 搜索，`max_apps≈90`；写入 **精选 featured** / 畅销等榜 + tags/价格/评分
- **Epic**：`free_and_search`，`count≈80`
- **TapTap**：`category=all`，`limit≈60`
- **GOG / Xbox / PSN / itch**：加大 limit；PSN `mode=all` 写 new/top/**featured**；itch 需可访问 RSS（可设 `HTTPS_PROXY`）
- **质量过滤**：空/过短标题、DLC/Soundtrack 等非游戏、可配置黑名单
- **定时**：APScheduler 默认每 360 分钟全平台并行 crawl（含 psn+itch）

## 给谁用？

### 游戏设计 / 开发（类型实验室）

侧栏 **「类型实验室」**：

1. **单点洞察**：双击标签 → 真实游戏数、平台、均分、价格带、评分分布、代表作（仅 DB 记录）
2. **共现组合**：两两共现排行 + **热力矩阵**；tooltip / 文案含来源与 `n=`
3. **空白机会**：高热标签 × 低共现，带样本数与置信说明；样本不足时显示「样本不足」
4. **组合详情**：真实游戏列表、评分分布、平台占比图
5. **收藏创意**：写入 `combo_ideas`（用户内容，非假游戏）

标签稀疏时：**多爬** Steam/Epic/TapTap，而不是 seed 假游戏。

### YC / 早期投资人（投资看板）

侧栏 **「投资看板」**（受众：Y Combinator 一类早期创业投资人，非传统发行/财报审计）：

1. **Market**：机会矩阵（高需求标签 × 低供给组合）+ 赛道卡片
2. **Why now**：限免、折扣潮、排行变动、资讯热度时间线
3. **Competition**：同组合代表作数量、评分/价格带密度
4. **Traction proxies**：TapTap 热度榜、Steam 瞬时在线、跨平台出现频次（诚实标注局限）
5. **品类 Thesis**：一键生成短文（真实统计模板；有 `OPENAI_API_KEY` 时可选 LLM）
6. **风险披露**：早期投资语境 — 非财务、样本偏差、非投资建议

### 买量 / UA（买量情报）

侧栏 **「买量情报」** 独立页面：

1. **平台目录**：Meta、Google UAC、TikTok、Unity/AppLovin、巨量、腾讯、快手、Bilibili、TapTap、Steam 等 — 来自 `data/ua_platforms.json` 规则配置，**不含 spend 金额**
2. **趋势与方向**：2024–2026 行业观察（`data/ua_trends.json`），诚实标注非实时 spend
3. **买量资讯**：公开 RSS 爬取（Game Developer / Mobile Dev Memo / 36氪），存入 `news_items`（`platform=ua`）
4. **品类推荐**：`GET /api/ua/recommendations?tags=RPG,MMO` — 条形图 + 出价模式饼图；可与类型实验室 URL `?tags=` 联动
5. **优化 Checklist**：LTV/CPI、归因、素材迭代等 — 本地 localStorage 勾选

**定时更新**：默认每 6 小时跑 `ua_news` spider（`UA_NEWS_INTERVAL_HOURS`）；页面可手动「刷新买量资讯」。

```bash
curl "http://127.0.0.1:8787/api/ua/platforms"
curl "http://127.0.0.1:8787/api/ua/trends"
curl "http://127.0.0.1:8787/api/ua/recommendations?tags=RPG,MMO"
curl "http://127.0.0.1:8787/api/ua/news"
curl "http://127.0.0.1:8787/api/ua/status"
curl -X POST "http://127.0.0.1:8787/api/ua/refresh"
```

### 总览

空库明确提示爬取；有数据时展示平台环图、柱状、价格波动等，并链到投资看板。

## 看板功能一览

| 区块 | 内容 |
|------|------|
| 总览 | 指标、平台环图/柱状、资讯与价差 |
| **市场地图** | 按角色（投资人/开发者/策划）给行动建议：机会象限散点、机会分排行、品类清单与代表作 |
| **投资看板** | 面向 YC：机会矩阵、Why now、竞争密度、traction 代理、品类 Thesis |
| **买量情报** | 平台目录、趋势、品类推荐、RSS 资讯、优化 Checklist |
| 资讯流 | 多平台新闻 |
| 历史曲线 | 价格、评分、在线人数 |
| 趋势 | 标签与启发式预测（样本不足会标明） |
| **类型实验室** | 单标签洞察、共现/热力、空白机会、创意收藏 |
| 比价 / 排行 / 目录 | 跨平台对比、TapTap 榜、游戏库 |
| 数据管理 | 库统计与 CRUD；Seed 默认 403 |

相关 API：

```bash
curl "http://127.0.0.1:8787/api/market/map"
curl "http://127.0.0.1:8787/api/invest/dashboard"
curl "http://127.0.0.1:8787/api/invest/thesis"
curl "http://127.0.0.1:8787/api/invest/thesis?tags=Roguelike,Deck-building"
curl "http://127.0.0.1:8787/api/tags/overview"
curl "http://127.0.0.1:8787/api/tags/Roguelike/insight"
curl "http://127.0.0.1:8787/api/combos?min_count=1&limit=20"
curl "http://127.0.0.1:8787/api/combos/query?tags=MMO,RPG"
curl "http://127.0.0.1:8787/api/combos/opportunities"
```

## 项目结构

```
game-intel-agent/
├── crawler/              # Scrapy 爬虫 + SqlitePipeline 入库
├── db/schema.sql         # 统一数据模型
├── data/game_intel.db    # 运行时 SQLite（gitignore）
├── mcp/                  # MCP Server + 查询工具
├── api/                  # FastAPI REST + crawl 调度 + invest/combos
├── dashboard/            # Vite + React + Recharts 看板
├── skills/game-intel/    # Skill 源文件（同步到各 Agent）
├── .cursor/              # Cursor MCP + Skill
├── .codex/               # Codex MCP 配置
├── .claude/              # Claude Code Skill
├── .codebuddy/           # Work Buddy Skill + 设置
├── .mcp.json             # Claude / Work Buddy 共享 MCP
├── CLAUDE.md             # Claude 项目上下文
└── docs/
    ├── AGENT_SETUP.md            # Cursor / Codex / Claude / Work Buddy 接入
    ├── PLATFORM_RESEARCH.md      # 各平台端点与合规调研
    └── CRAWLER_CAPABILITIES.md   # 爬虫能力：能爬什么、怎么爬
```

## MCP 工具

- `get_game_by_platform(platform, id)`
- `compare_prices(title)`
- `get_platform_trends(platform, days)`
- `get_taptap_rankings(category)`
- `get_market_map(limit)` — 市场地图：品类供需指数、机会象限、按角色的行动建议
- `get_invest_brief()` — 投资简报：结论卡 + 赛道清单（竞争度/口碑/置信度）

## AI Agent 接入

支持 **Cursor**、**Codex**、**Claude Code**、**Work Buddy**、**OpenCode** 五种助手，共享 MCP 与 Skill；根目录 `AGENTS.md` 为通用 Agent 操作指南：

| Agent | MCP 配置 | Skill / 指南路径 |
|-------|----------|------------|
| Cursor | `.cursor/mcp.json` | `.cursor/skills/game-intel/` |
| Codex | `.codex/config.toml` | `.agents/skills/game-intel/` + `AGENTS.md` |
| Claude Code | `.mcp.json` | `.claude/skills/game-intel/` |
| Work Buddy | `.mcp.json` | `.codebuddy/skills/game-intel/` |
| OpenCode | `opencode.json` | `AGENTS.md` |

Skill 源文件：`skills/game-intel/SKILL.md`。修改后运行：

```bash
python scripts/sync-agent-skills.py
```

详细接入步骤见 [docs/AGENT_SETUP.md](docs/AGENT_SETUP.md)。

## 生产部署

生产环境建议：

```bash
cp .env.example .env
# 设置 APP_ENV=production, API_KEY, CORS_ORIGINS

cd dashboard && npm run build
docker compose up -d --build   # 或见 docs/DEPLOYMENT.md
```

关键能力：

- **API 认证**：写操作（crawl/删库/seed）需 `X-API-Key`（`API_KEY` 环境变量）
- **健康检查**：`/api/health/live` + `/api/health/ready`
- **TapTap 合规爬取**：默认 `mode=pages`（解析 `/top/` 页面 + ld+json）
- **MCP 修复**：包名 `game_intel_mcp`，避免与 pip `mcp` 冲突
- **DB 维护**：`python scripts/prune_snapshots.py --days 90`

完整指南：[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)

## 合规提示

- Steam：Store API 有非官方限制，请控制频率
- Epic：公开 GraphQL/REST
- TapTap：robots.txt **禁止** `/webapiv2/`，详情页优先；API 模式需自控频率

详见 [docs/PLATFORM_RESEARCH.md](docs/PLATFORM_RESEARCH.md) · [docs/CRAWLER_CAPABILITIES.md](docs/CRAWLER_CAPABILITIES.md)
