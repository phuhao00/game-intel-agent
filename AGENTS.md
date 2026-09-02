# Game Intel Agent — AI Agent 操作指南

多平台游戏情报采集与市场分析系统（Steam / Epic / TapTap / GOG / Xbox / PSN / itch.io）。
本文件面向 AI 编码 Agent（Codex、OpenCode、Cursor、WorkBuddy 等）。

## 核心原则

- **禁止造数**：默认不写入演示假游戏/假标签。空库时先爬取；仅当显式设置 `FORCE_DEMO_SEED=1` 时才允许演示 seed。
- 结论必须可溯源到真实爬取数据；样本不足时如实标注 `insufficient`。

## 常用命令

```bash
pip install -r requirements.txt
playwright install chromium

python -m api.main                # FastAPI :8787
cd dashboard && npm run dev       # React 看板 :5173
cd dashboard && npm run build     # tsc 类型检查 + Vite 构建

python -m pytest tests -q         # 测试
python scripts/sync-agent-skills.py  # 修改 skills/game-intel/SKILL.md 后必须运行

curl -X POST "http://127.0.0.1:8787/api/crawl?wait=true"   # 全平台爬取
curl "http://127.0.0.1:8787/api/health"
```

## 项目结构

```
crawler/          Scrapy 爬虫 + SqlitePipeline（7 平台 spider）
api/              FastAPI REST：crawl 调度、invest/market/combos 聚合、db 管理
api/market.py     市场地图聚合（品类供需/机会象限/角色建议）
api/cache.py      进程内 TTL 缓存（爬取完成与 CRUD 后自动失效）
game_intel_mcp/   MCP Server（stdio）+ 查询工具
dashboard/        Vite + React 看板（面板级 React.lazy 分包）
db/schema.sql     统一数据模型（SQLite，含性能索引）
skills/game-intel/SKILL.md   Skill 源文件（同步到各 Agent 目录）
```

## MCP 工具（`python -m game_intel_mcp.server`，stdio）

| 工具 | 用途 |
|------|------|
| `get_game_by_platform(platform, id)` | 按平台 ID 查游戏详情（价格/评分/标签/在线） |
| `compare_prices(title)` | 跨平台比价 |
| `get_platform_trends(platform, days)` | 平台价格变动/免费/资讯统计 |
| `get_taptap_rankings(category, limit)` | TapTap 排行榜快照 |
| `get_market_map(limit)` | 市场地图：品类供需指数、机会象限、投资人/开发者/策划行动建议 |
| `get_invest_brief()` | 投资简报：结论卡 + 赛道清单（竞争度/口碑/置信度） |

各 Agent 的 MCP 配置：

| Agent | 配置文件 |
|-------|----------|
| Cursor | `.cursor/mcp.json` |
| Codex | `.codex/config.toml`（需 trusted） |
| Claude Code / WorkBuddy | `.mcp.json` |
| OpenCode | `opencode.json` |

## 关键 API（分析类均带 TTL 缓存，写操作后自动失效）

- `GET /api/market/map?limit=24` — 市场地图（回答“做什么类型有市场”）
- `GET /api/invest/summary` · `/api/invest/dashboard` · `/api/invest/picks?sort=`
- `GET /api/combos/opportunities` — 稀缺高潜标签组合
- `GET /api/tags/{tag}/insight` — 单品类洞察
- `POST /api/crawl?wait=true` — 全平台爬取（完成后缓存自动失效）

## 开发约定

- 环境变量 `GAME_INTEL_DB` 覆盖数据库路径；`GAME_INTEL_CACHE_TTL` 覆盖缓存秒数（默认 120）。
- 修改 `skills/game-intel/SKILL.md` 后运行 `python scripts/sync-agent-skills.py` 同步到 `.cursor/.agents/.claude/.codebuddy`。
- 新增聚合端点时：批量查询代替 N+1、接入 `api.cache.get_or_build`、写路径调用 `invalidate()`。
- 前端新增重面板用 `React.lazy` 按需加载；图表组件用 `memo` 包裹。
- itch.io 国内常需代理（`HTTPS_PROXY`）；TapTap 遵守 robots.txt。

详细文档：`README.md`、`docs/AGENT_SETUP.md`、`docs/CRAWLER_CAPABILITIES.md`
