"""Tests for industry enrichment schema and idempotency."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from api.industry_enrich import enrich_one_row


class IndustryEnrichTests(unittest.TestCase):
    def setUp(self) -> None:
        # enrich_one_row 内部通过 api.db.connect() 打开连接（读 GAME_INTEL_DB），
        # 这里指向临时库并清空 API Key，验证无 Key 时的幂等落库。
        self.tmp = tempfile.TemporaryDirectory()
        db_file = Path(self.tmp.name) / "enrich_test.db"
        self.env_patch = patch.dict(
            os.environ,
            {"OPENAI_API_KEY": "", "GAME_INTEL_DB": str(db_file)},
            clear=False,
        )
        self.env_patch.start()

        from api.db import connect, init_schema

        self.conn = connect()
        init_schema(self.conn)
        self.conn.execute(
            """
            INSERT INTO news_items
                (platform, platform_id, title, url, summary, published_at, captured_at)
            VALUES ('industry', 'producer', 'Test Director announces new IP', 'https://example.com/a', 'A summary', datetime('now'), datetime('now'))
            """
        )
        self.conn.commit()
        row = self.conn.execute(
            "SELECT id, platform_id AS category, title, summary FROM news_items LIMIT 1"
        ).fetchone()
        self.row = {k: row[k] for k in row.keys()}

    def tearDown(self) -> None:
        self.conn.close()
        self.env_patch.stop()
        self.tmp.cleanup()

    def test_schema_has_enriched_table(self) -> None:
        row = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='industry_intel_enriched'"
        ).fetchone()
        self.assertIsNotNone(row)

    def test_enrich_idempotent_without_api_key(self) -> None:
        first = enrich_one_row(self.row)
        self.assertEqual(first["status"], "pending")

        second = enrich_one_row(self.row)
        self.assertFalse(second.get("skipped"))
        self.assertEqual(second.get("status"), "pending")

        count = self.conn.execute(
            "SELECT COUNT(*) AS c FROM industry_intel_enriched WHERE news_id = ?",
            (int(self.row["id"]),),
        ).fetchone()["c"]
        self.assertEqual(count, 1)


if __name__ == "__main__":
    unittest.main()
