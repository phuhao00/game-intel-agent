# Game Intel Agent

多平台游戏情报采集系统：Steam · Epic · TapTap · GOG · Xbox · PlayStation · itch.io

## 核心原则

- **禁止造数**：默认不写入演示假游戏/假标签。空库时先爬取，勿用 seed 造假。
- 仅当显式设置 `FORCE_DEMO_SEED=1` 时才允许演示 seed/enrich。

## 技术栈

- 爬虫：Scrapy + Playwright → SQLite（`data/game_intel.db`）
- API：FastAPI（`:8787`）
- 前端：React Dashboard（`:5173`）
- MCP：`python -m mcp.server`（stdio）

## 常用命令

```bash
pip install -r requirements.txt
playwright install chromium

python -m api.main
cd dashboard && npm run dev

curl -X POST "http://127.0.0.1:8787/api/crawl?wait=true"
curl "http://127.0.0.1:8787/api/health"
```

## 项目结构

```
crawler/     Scrapy 爬虫 + SqlitePipeline
api/         FastAPI REST + crawl 调度 + invest/combos
mcp/         MCP Server + 查询工具
dashboard/   Vite + React 看板
db/schema.sql 统一数据模型
```

## MCP 工具

- `get_game_by_platform(platform, id)`
- `compare_prices(title)`
- `get_platform_trends(platform, days)`
- `get_taptap_rankings(category)`
- `get_market_map(limit)` — 品类供需/机会象限/角色行动建议
- `get_invest_brief()` — 投资简报（结论卡 + 赛道清单）

MCP 配置见项目根目录 `.mcp.json`。Skill 见 `.claude/skills/game-intel/SKILL.md`。

## 开发约定

- 修改 Skill 源文件 `skills/game-intel/SKILL.md` 后运行 `python scripts/sync-agent-skills.py`
- 环境变量 `GAME_INTEL_DB` 可覆盖数据库路径
- itch.io 国内常需代理；TapTap 遵守 robots.txt

详细文档：`README.md`、`docs/AGENT_SETUP.md`、`docs/CRAWLER_CAPABILITIES.md`
