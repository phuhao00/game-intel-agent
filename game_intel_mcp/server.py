"""Game Intel Agent MCP Server (MCP SDK 2.x)."""

from __future__ import annotations

import json
import sys
from typing import Literal

from mcp.server.mcpserver import MCPServer

from api.db import db_path
from game_intel_mcp.tools.game import get_game_by_platform
from game_intel_mcp.tools.market import get_invest_brief, get_market_map
from game_intel_mcp.tools.price import compare_prices
from game_intel_mcp.tools.trends import get_platform_trends, get_taptap_rankings

mcp = MCPServer("game-intel-agent")

Platform = Literal["steam", "epic", "taptap", "gog", "xbox", "psn", "itch"]
TapCategory = Literal["hot", "played", "reserve", "sell", "new", "exclusive"]


def _dump(result: object) -> str:
    return json.dumps(result, ensure_ascii=False, indent=2)


@mcp.tool(description="按平台和平台 ID 查询游戏详情（含最新价格、评分、标签）")
def get_game_by_platform_tool(platform: Platform, id: str) -> str:  # noqa: A002
    return _dump(get_game_by_platform(platform, id, db_path=str(db_path())))


@mcp.tool(description="跨平台比价：按游戏标题模糊匹配各商店最新价格")
def compare_prices_tool(title: str) -> str:
    return _dump(compare_prices(title, db_path=str(db_path())))


@mcp.tool(description="获取指定平台近 N 天的价格变动、免费游戏、新闻统计")
def get_platform_trends_tool(platform: Platform, days: int = 7) -> str:
    return _dump(get_platform_trends(platform, days, db_path=str(db_path())))


@mcp.tool(description="获取 TapTap 排行榜最新快照")
def get_taptap_rankings_tool(category: TapCategory = "hot", limit: int = 20) -> str:
    return _dump(get_taptap_rankings(category, limit=limit, db_path=str(db_path())))


@mcp.tool(
    description=(
        "市场地图：品类级供给/需求/质量指数、机会象限（机会窗口/主流红海/冷门待验证/退潮拥挤）"
        "以及投资人/开发者/策划三种角色的行动建议。回答『什么类型的游戏有市场』用这个。"
    )
)
def get_market_map_tool(limit: int = 20) -> str:
    return _dump(get_market_map(limit=limit, db_path=str(db_path())))


@mcp.tool(
    description="投资简报：白话结论卡 + 值得看的赛道（含竞争度、口碑、置信度、代表作）"
)
def get_invest_brief_tool() -> str:
    return _dump(get_invest_brief(db_path=str(db_path())))


def main() -> None:
    print(f"[game-intel-mcp] db={db_path()}", file=sys.stderr)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
