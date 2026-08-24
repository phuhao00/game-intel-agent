"""Game Intel Agent MCP Server."""

from __future__ import annotations

import asyncio
import os
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from mcp.tools.game import get_game_by_platform
from mcp.tools.price import compare_prices
from mcp.tools.trends import get_platform_trends, get_taptap_rankings

server = Server("game-intel-agent")

DB_PATH = os.environ.get("GAME_INTEL_DB", "data/game_intel.db")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="get_game_by_platform",
            description="按平台和平台 ID 查询游戏详情（含最新价格、评分、标签）",
            inputSchema={
                "type": "object",
                "properties": {
                    "platform": {
                        "type": "string",
                        "enum": ["steam", "epic", "taptap", "gog", "xbox", "psn", "itch"],
                    },
                    "id": {
                        "type": "string",
                        "description": "平台侧 ID（Steam appid / Epic namespace:offerId / TapTap id / GOG id / Xbox ProductId / PSN id / itch author/slug）",
                    },
                },
                "required": ["platform", "id"],
            },
        ),
        Tool(
            name="compare_prices",
            description="跨平台比价：按游戏标题模糊匹配各商店最新价格",
            inputSchema={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "游戏名称关键词"},
                },
                "required": ["title"],
            },
        ),
        Tool(
            name="get_platform_trends",
            description="获取指定平台近 N 天的价格变动、免费游戏、新闻统计",
            inputSchema={
                "type": "object",
                "properties": {
                    "platform": {
                        "type": "string",
                        "enum": ["steam", "epic", "taptap", "gog", "xbox", "psn", "itch"],
                    },
                    "days": {"type": "integer", "default": 7, "minimum": 1, "maximum": 90},
                },
                "required": ["platform"],
            },
        ),
        Tool(
            name="get_taptap_rankings",
            description="获取 TapTap 排行榜最新快照",
            inputSchema={
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "enum": ["hot", "played", "reserve", "sell", "new", "exclusive"],
                        "default": "hot",
                    },
                    "limit": {"type": "integer", "default": 20, "minimum": 1, "maximum": 100},
                },
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
    import json

    kwargs = {"db_path": DB_PATH}

    if name == "get_game_by_platform":
        result = get_game_by_platform(
            arguments["platform"],
            arguments["id"],
            **kwargs,
        )
    elif name == "compare_prices":
        result = compare_prices(arguments["title"], **kwargs)
    elif name == "get_platform_trends":
        result = get_platform_trends(
            arguments["platform"],
            arguments.get("days", 7),
            **kwargs,
        )
    elif name == "get_taptap_rankings":
        result = get_taptap_rankings(
            arguments.get("category", "hot"),
            limit=arguments.get("limit", 20),
            **kwargs,
        )
    else:
        raise ValueError(f"Unknown tool: {name}")

    return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]


async def _run():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main():
    asyncio.run(_run())


if __name__ == "__main__":
    main()
