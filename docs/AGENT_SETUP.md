# AI Agent 接入指南

本项目支持 **Cursor**、**Codex**、**Claude Code**、**Work Buddy (CodeBuddy)** 四种 AI 编程助手，通过 MCP 共享同一套游戏情报查询工具。

## 前置条件

```bash
pip install -r requirements.txt
playwright install chromium
```

确保 `python` 在 PATH 中，且项目根目录可执行 `python -m game_intel_mcp.server`。

## MCP 配置一览

| Agent | 配置文件 | 说明 |
|-------|----------|------|
| **Cursor** | `.cursor/mcp.json` | 使用 `${workspaceFolder}`，随工作区自动加载 |
| **Codex** | `.codex/config.toml` | 需将项目标记为 **trusted** 后生效 |
| **Claude Code** | `.mcp.json` | 项目根目录，首次连接需 UI 审批 |
| **Work Buddy** | `.mcp.json` | 与 Claude 共用；`.codebuddy/settings.json` 预授权 MCP |

### MCP 工具

- `get_game_by_platform` — 按平台 ID 查游戏
- `compare_prices` — 跨平台比价
- `get_platform_trends` — 平台趋势统计
- `get_taptap_rankings` — TapTap 排行榜

启动方式（各 Agent 自动拉起，无需手动）：

```bash
python -m game_intel_mcp.server
```

环境变量 `GAME_INTEL_DB` 可覆盖数据库路径（默认 `data/game_intel.db`）。

## Skill 配置一览

Skill 源文件位于 `skills/game-intel/SKILL.md`，同步到各 Agent 目录：

| Agent | Skill 路径 |
|-------|------------|
| Cursor | `.cursor/skills/game-intel/SKILL.md` |
| Codex | `.agents/skills/game-intel/SKILL.md` |
| Claude Code | `.claude/skills/game-intel/SKILL.md` |
| Work Buddy | `.codebuddy/skills/game-intel/SKILL.md` |

修改 Skill 后同步：

```bash
python scripts/sync-agent-skills.py
```

## 各 Agent 快速接入

### Cursor

1. 用 Cursor 打开本项目
2. MCP 自动读取 `.cursor/mcp.json`
3. Skill 位于 `.cursor/skills/game-intel/`
4. 在 Agent 对话中可直接调用 MCP 工具或引用 game-intel skill

### Codex (OpenAI)

1. 用 Codex CLI / IDE 扩展打开本项目
2. **Trust 本项目**（否则忽略 `.codex/config.toml`）
3. MCP 从 `.codex/config.toml` 加载 `game-intel-agent`
4. Skill 从 `.agents/skills/game-intel/` 发现
5. 验证：`codex mcp list` 或询问 Agent 是否能看到 MCP 工具

### Claude Code

1. 用 Claude Code 打开本项目
2. 读取 `.mcp.json` 与 `CLAUDE.md`
3. 首次使用 MCP 时在 UI 中批准 `game-intel-agent`
4. Skill 位于 `.claude/skills/game-intel/`
5. 手动触发：`/game-intel` 或描述游戏情报相关任务

### Work Buddy (CodeBuddy)

1. 用 CodeBuddy 打开本项目
2. 读取 `.mcp.json` 与 `.codebuddy/CODEBUDDY.md`
3. `.codebuddy/settings.json` 已预授权 `mcp__game-intel-agent`
4. Skill 位于 `.codebuddy/skills/game-intel/`
5. 非交互模式需额外设置：

```bash
codebuddy --settings '{"enabledMcpjsonServers": ["game-intel-agent"]}' -p "查 Steam CS2 价格"
```

## 项目上下文文件

| 文件 | 用途 |
|------|------|
| `CLAUDE.md` | Claude Code 项目记忆 |
| `.codebuddy/CODEBUDDY.md` | Work Buddy 项目记忆 |
| `README.md` | 完整功能与 API 文档 |

## 常见问题

| 问题 | 处理 |
|------|------|
| MCP 无数据 | 先 `curl -X POST http://127.0.0.1:8787/api/crawl?wait=true` 或跑 scrapy |
| Codex 看不到 MCP | 确认项目已 trusted；检查 `.codex/config.toml` |
| Claude 要求审批 MCP | 在 UI 批准，或 `claude mcp reset-project-choices` 后重试 |
| Work Buddy MCP 被 deny | 检查 `.codebuddy/settings.json` 的 `permissions.allow` |
| Skill 未更新 | 运行 `python scripts/sync-agent-skills.py` |

## 目录结构

```
game-intel-agent/
├── .cursor/mcp.json          # Cursor MCP
├── .codex/config.toml        # Codex MCP
├── .mcp.json                 # Claude + Work Buddy MCP
├── .codebuddy/
│   ├── CODEBUDDY.md          # Work Buddy 项目记忆
│   ├── settings.json         # MCP 权限
│   └── skills/game-intel/    # Work Buddy Skill
├── .claude/skills/game-intel/ # Claude Skill
├── .agents/skills/game-intel/ # Codex Skill
├── .cursor/skills/game-intel/ # Cursor Skill
├── skills/game-intel/        # Skill 源文件（canonical）
├── scripts/sync-agent-skills.py
├── CLAUDE.md
└── mcp/server.py             # MCP Server 入口
```
