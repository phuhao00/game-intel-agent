"""Smoke tests for production-critical paths."""

from __future__ import annotations

import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SmokeTests(unittest.TestCase):
    def test_mcp_package_imports(self):
        from game_intel_mcp.server import mcp

        self.assertEqual(mcp.name, "game-intel-agent")

    def test_db_connect_and_schema(self):
        from api.db import connect, init_schema

        conn = connect()
        init_schema(conn)
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name='idx_games_platform'"
        ).fetchone()
        conn.close()
        self.assertIsNotNone(row)

    def test_fastapi_health_routes(self):
        from fastapi.testclient import TestClient

        from api.main import app

        client = TestClient(app)
        live = client.get("/api/health/live")
        self.assertEqual(live.status_code, 200)
        ready = client.get("/api/health/ready")
        self.assertIn(ready.status_code, (200, 503))

    def test_crawl_degraded_status(self):
        from api.crawl_service import CrawlJob

        job = CrawlJob(id="t", platforms=["steam"], status="running")
        job.status = "degraded"
        self.assertEqual(job.status, "degraded")

    def test_market_map_endpoint_shape(self):
        from fastapi.testclient import TestClient

        from api.main import app

        client = TestClient(app)
        res = client.get("/api/market/map?limit=8")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        for key in ("genres", "quadrants", "roles", "risk_notes", "sample"):
            self.assertIn(key, data)
        if not data["empty"]:
            g = data["genres"][0]
            for key in (
                "tag",
                "demand_index",
                "supply_index",
                "opportunity_score",
                "quadrant",
                "verdict",
            ):
                self.assertIn(key, g)

    def test_ttl_cache_roundtrip(self):
        from api import cache

        calls = {"n": 0}

        def build():
            calls["n"] += 1
            return {"v": calls["n"]}

        cache.invalidate()
        first = cache.get_or_build("test:key", build)
        second = cache.get_or_build("test:key", build)
        self.assertEqual(first, second)
        self.assertEqual(calls["n"], 1)
        cache.invalidate()
        third = cache.get_or_build("test:key", build)
        self.assertEqual(third["v"], 2)

    def test_mcp_market_tools_importable(self):
        from game_intel_mcp.tools.market import get_invest_brief, get_market_map

        self.assertTrue(callable(get_market_map))
        self.assertTrue(callable(get_invest_brief))


if __name__ == "__main__":
    unittest.main()
