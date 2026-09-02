---
name: game-intel
description: 游戏情报 Agent — 爬取 Steam/Epic/TapTap/GOG/Xbox/PSN/itch 数据，通过 MCP 工具查询市场地图、投资简报、比价与排行榜趋势，并驱动 Dashboard/API 工作流。适用于 Cursor、Codex、Claude Code、Work Buddy、OpenCode。
---

# Game Intel Agent Skill

## Instructions

本 Skill 用于驱动多平台游戏情报采集与查询。**禁止造数**：默认不写入演示假数据，空库时需先爬取。

### 环境准备

```bash
pip install -r requirements.txt
playwright install chromium
```

### 爬虫运行

```bash
# Steam（指定 appid 或搜索）
scrapy crawl steam -a app_ids=730,570
scrapy crawl steam -a search_term=艾尔登

# Epic 免费游戏
scrapy crawl epic -a mode=free

# TapTap 排行榜
scrapy crawl taptap -a category=hot -a limit=50

# GOG / Xbox / PSN / itch.io
scrapy crawl gog -a limit=48 -a pages=1
scrapy crawl xbox -a limit=40
scrapy crawl psn -a mode=new -a limit=24 -a fetch_details=1
scrapy crawl itch -a mode=featured -a limit=40
```

### API / Dashboard

```bash
python -m api.main          # http://127.0.0.1:8787
cd dashboard && npm run dev # http://127.0.0.1:5173

curl -X POST "http://127.0.0.1:8787/api/crawl?wait=true"
curl "http://127.0.0.1:8787/api/market/map"          # 市场地图（品类供需/机会象限/角色建议）
curl "http://127.0.0.1:8787/api/invest/dashboard"
curl "http://127.0.0.1:8787/api/combos/opportunities"
```

分析类端点带 TTL 缓存（默认 120s，可用 `GAME_INTEL_CACHE_TTL` 调整）；爬取完成或数据 CRUD 后自动失效。

### MCP 工具

| 工具 | 用途 |
|------|------|
| `get_game_by_platform` | 按平台 ID 查游戏详情 |
| `compare_prices` | 跨平台比价 |
| `get_platform_trends` | 平台趋势（价格/免费/新闻） |
| `get_taptap_rankings` | TapTap 排行榜快照 |
| `get_market_map` | 市场地图：品类供需指数、机会象限、投资人/开发者/策划行动建议 |
| `get_invest_brief` | 投资简报：结论卡 + 赛道清单（竞争度/口碑/置信度/代表作） |

MCP Server 启动：`python -m game_intel_mcp.server`（stdio，各 Agent 通过项目 MCP 配置自动拉起）。

### 多 Agent 配置

| Agent | MCP 配置 | Skill 路径 |
|-------|----------|------------|
| Cursor | `.cursor/mcp.json` | `.cursor/skills/game-intel/` |
| Codex | `.codex/config.toml` | `.agents/skills/game-intel/` |
| Claude Code | `.mcp.json` | `.claude/skills/game-intel/` |
| Work Buddy | `.mcp.json` | `.codebuddy/skills/game-intel/` |
| OpenCode | `opencode.json` | 根目录 `AGENTS.md` |

修改本 Skill 后运行：`python scripts/sync-agent-skills.py`

## Examples

- "现在做什么类型的游戏有市场？" → `get_market_map(limit=20)`（看机会窗口象限 + 角色建议）
- "给投资人一份赛道简报" → `get_invest_brief()`
- "查一下 Steam 上 CS2 的当前价格和在线人数" → `get_game_by_platform(platform=steam, id=730)`
- "艾尔登法环各平台多少钱" → `compare_prices(title=艾尔登法环)`
- "Epic 最近一周有哪些免费游戏" → `get_platform_trends(platform=epic, days=7)`
- "TapTap 热门榜前 20" → `get_taptap_rankings(category=hot, limit=20)`
- "触发全平台爬取并看投资看板" → POST `/api/crawl?wait=true` → GET `/api/invest/dashboard`

## Performance Notes

- Steam `appdetails` 限速约 1 req/2s，批量爬取需队列化
- Epic GraphQL 无需 Key，但 schema 可能变更
- TapTap 需 `X-UA` 参数，WAF 场景用 Playwright 预热
- itch.io 国内常需 `HTTPS_PROXY` / `HTTP_PROXY`

## Troubleshooting

| 问题 | 处理 |
|------|------|
| Steam 429/403 | 降低并发，增加 DOWNLOAD_DELAY |
| TapTap INVALID_XUA | 检查 settings.TAPTAP_XUA |
| Epic GraphQL 空结果 | 检查 country/locale 参数 |
| MCP 无数据 | 先运行爬虫写入 data/game_intel.db |
| Codex MCP 不加载 | 将项目标记为 trusted |
| Claude/Work Buddy MCP 需审批 | 首次连接时在 UI 中批准 `.mcp.json` 里的 server |
