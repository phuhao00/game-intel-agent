# 生产部署指南

## 推荐架构

```
浏览器 → nginx:80 (静态 Dashboard + /api 反代) → FastAPI:8787 → SQLite (/data)
                                              ↘ Scrapy 子进程（按需 crawl）
MCP Agents → game_intel_mcp.server (stdio) → 同一 SQLite
```

## 方式一：Docker Compose（推荐）

```bash
cp .env.example .env
# 编辑 .env：设置 API_KEY、CORS_ORIGINS

cd dashboard && npm ci && npm run build && cd ..
docker compose up -d --build
```

- Dashboard: http://localhost:8080
- API 直连: http://localhost:8787
- 健康检查: `curl http://localhost:8787/api/health/ready`

数据持久化在 Docker volume `game-intel-data`。

## 方式二：裸机 / systemd

### 1. 依赖

```bash
pip install -r requirements.txt
playwright install chromium
cd dashboard && npm ci && npm run build
```

### 2. 环境变量

```bash
cp .env.example .env
export APP_ENV=production
export API_KEY=your-secret-key
export REQUIRE_API_KEY=1
export CORS_ORIGINS=https://your-domain.com
export CRAWL_SCHEDULE_ENABLED=0   # 建议用 cron 触发 crawl
export PURGE_TAGS_ON_STARTUP=0
```

### 3. 启动 API

```bash
uvicorn api.main:app --host 0.0.0.0 --port 8787 --workers 1
```

> SQLite 仅支持单 worker。多实例需改用 PostgreSQL 并外置 crawl 调度。

### 4. nginx 反代

参考 `deploy/nginx.conf`：

- `/` → `dashboard/dist`
- `/api/` → `http://127.0.0.1:8787`

生产 build 时若 API 与前端不同域，设置 `VITE_API_BASE_URL=https://api.example.com`。

若 Dashboard 需触发 crawl，build 时设置 `VITE_API_KEY`（与 `API_KEY` 相同）。

## 定时任务

### 数据爬取（建议外部 cron，而非 API 内置调度）

```bash
curl -X POST -H "X-API-Key: $API_KEY" "http://127.0.0.1:8787/api/crawl?wait=true"
```

### 快照清理（控制 DB 体积）

```bash
python scripts/prune_snapshots.py --days 90
```

## 运维检查清单

| 检查项 | 命令 |
|--------|------|
| 存活 | `curl /api/health/live` |
| 就绪 | `curl /api/health/ready` |
| 最近 crawl | `curl /api/crawl/status` |
| MCP 启动 | `python -m game_intel_mcp.server`（stdio，Agent 自动拉起） |
| 测试 | `python -m pytest tests/ -q` |

## 安全基线

1. **必须**设置 `API_KEY` + `REQUIRE_API_KEY=1`（生产）
2. **必须**配置 `CORS_ORIGINS` 白名单
3. 生产关闭 `API_DOCS_ENABLED`
4. 不要将 `.env` 提交到 git
5. MCP 配置文件入库前审查（含 shell command）

## 故障排查

| 现象 | 处理 |
|------|------|
| TapTap 0 条目 | 已切换 `mode=pages`；检查网络/WAF |
| itch 超时 | 设置 `HTTPS_PROXY` |
| DB locked | 确保单 worker；检查并行 crawl |
| MCP 无法启动 | 使用 `python -m game_intel_mcp.server`（非 `mcp.server`） |
| crawl 401 | Dashboard 需 `VITE_API_KEY` 与 API 一致 |

详见 [AGENT_SETUP.md](AGENT_SETUP.md)、[CRAWLER_CAPABILITIES.md](CRAWLER_CAPABILITIES.md)。
