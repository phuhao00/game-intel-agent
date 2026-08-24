---
name: game-intel
description: 游戏情报 Agent — 爬取 Steam/Epic/TapTap/GOG/Xbox/PSN/itch 数据并通过 MCP 工具查询比价与排行榜趋势
---

# Game Intel Agent Skill

## Instructions

本 Skill 用于驱动多平台游戏情报采集与查询。

### 爬虫运行

```bash
cd e:/game-intel-agent
pip install -r requirements.txt
playwright install chromium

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

### MCP 工具

| 工具 | 用途 |
|------|------|
| `get_game_by_platform` | 按平台 ID 查游戏详情 |
| `compare_prices` | 跨平台比价 |
| `get_platform_trends` | 平台趋势（价格/免费/新闻） |
| `get_taptap_rankings` | TapTap 排行榜快照 |

### Harness 集成

可将爬虫作为 Harness Pipeline 定时任务：

1. 创建 Secret 存储代理/数据库连接
2. Pipeline Step: `pip install -r requirements.txt && scrapy crawl steam && scrapy crawl epic && scrapy crawl taptap && scrapy crawl gog && scrapy crawl xbox`
3. 部署 MCP Server 为常驻服务供 Codex Agent 调用

## Examples

- "查一下 Steam 上 CS2 的当前价格和在线人数" → `get_game_by_platform(platform=steam, id=730)`
- "艾尔登法环各平台多少钱" → `compare_prices(title=艾尔登法环)`
- "Epic 最近一周有哪些免费游戏" → `get_platform_trends(platform=epic, days=7)`
- "TapTap 热门榜前 20" → `get_taptap_rankings(category=hot, limit=20)`

## Performance Notes

- Steam `appdetails` 限速约 1 req/2s，批量爬取需队列化
- Epic GraphQL 无需 Key，但 schema 可能变更
- TapTap 需 `X-UA` 参数，WAF 场景用 Playwright 预热

## Troubleshooting

| 问题 | 处理 |
|------|------|
| Steam 429/403 | 降低并发，增加 DOWNLOAD_DELAY |
| TapTap INVALID_XUA | 检查 settings.TAPTAP_XUA |
| Epic GraphQL 空结果 | 检查 country/locale 参数 |
| MCP 无数据 | 先运行爬虫写入 data/game_intel.db |
