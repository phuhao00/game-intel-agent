"""MCP tool implementations for game-intel-agent."""

from mcp.tools.game import get_game_by_platform
from mcp.tools.price import compare_prices
from mcp.tools.trends import get_platform_trends, get_taptap_rankings

__all__ = [
    "get_game_by_platform",
    "compare_prices",
    "get_platform_trends",
    "get_taptap_rankings",
]
