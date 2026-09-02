#!/usr/bin/env python3
"""Build industry daily digest rollups from enriched news."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.industry_enrich import build_daily_digest, enrich_pending  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Build industry daily digest per category")
    parser.add_argument("--date", help="YYYY-MM-DD (default: today)")
    parser.add_argument("--category", help="producer|direction|company|general")
    parser.add_argument("--enrich-first", action="store_true", help="Run pending enrichment before digest")
    parser.add_argument("--enrich-limit", type=int, default=50)
    args = parser.parse_args()

    if args.enrich_first:
        result = enrich_pending(limit=args.enrich_limit)
        print("enrich:", result)

    out = build_daily_digest(digest_date=args.date, category=args.category)
    print("digest:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
