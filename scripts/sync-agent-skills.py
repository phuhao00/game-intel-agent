#!/usr/bin/env python3
"""将 skills/game-intel/SKILL.md 同步到各 AI Agent 的 Skill 目录。"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "skills" / "game-intel" / "SKILL.md"

TARGETS = [
    ROOT / ".cursor" / "skills" / "game-intel" / "SKILL.md",
    ROOT / ".agents" / "skills" / "game-intel" / "SKILL.md",
    ROOT / ".claude" / "skills" / "game-intel" / "SKILL.md",
    ROOT / ".codebuddy" / "skills" / "game-intel" / "SKILL.md",
]


def main() -> int:
    if not SOURCE.is_file():
        print(f"Source not found: {SOURCE}", file=sys.stderr)
        return 1

    for target in TARGETS:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SOURCE, target)
        print(f"synced -> {target.relative_to(ROOT)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
