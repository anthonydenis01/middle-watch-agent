#!/usr/bin/env python3
"""Repository hygiene checks that run in CI next to gitleaks.

Fails on:
- an em dash in anything written for people to read (docs, README, site copy)
- any committed file over 5 MB (raw data dumps belong in S3, not git)
- any committed .env file other than .env.example
- the word linkedin.com outside the one allowed About-page link and the rules themselves
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT_EXT = {".md", ".astro", ".html", ".txt", ".mdx", ".json", ".ts", ".tsx", ".css"}
PROSE_DIRS = ("docs/", "site/src/", "README.md", "STATE.md", "prompts/")
MAX_BYTES = 5 * 1024 * 1024
LINKEDIN_OK = {"BRIEF.md", "scripts/check_repo.py", "site/src/pages/about.astro",
               "docs/LEARN.md", "STATE.md", "prompts/browser/README.md",
               "prompts/codex/01-site.md"}


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True,
                         check=True).stdout
    return [line for line in out.splitlines() if line]


def main() -> int:
    errors: list[str] = []
    for rel in tracked():
        p = ROOT / rel
        if not p.is_file():
            continue
        if p.stat().st_size > MAX_BYTES:
            errors.append(f"{rel}: {p.stat().st_size / 1e6:.1f} MB, over the 5 MB limit")
        name = p.name
        if name.startswith(".env") and name != ".env.example":
            errors.append(f"{rel}: .env files must never be committed")
        if p.suffix not in TEXT_EXT and name not in ("README.md",):
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        if rel.startswith(PROSE_DIRS) or rel in PROSE_DIRS:
            for i, line in enumerate(text.splitlines(), 1):
                if "—" in line:
                    errors.append(f"{rel}:{i}: em dash (use a comma or a period)")
        if "linkedin.com" in text and rel not in LINKEDIN_OK:
            errors.append(f"{rel}: mentions linkedin.com")
    for e in errors:
        print(f"FAIL {e}")
    print(f"checked {len(tracked())} files, {len(errors)} problems")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
