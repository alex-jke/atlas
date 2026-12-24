#!/usr/bin/env python3
"""Every row in notes/NOTES.md → Decisions must say how its effect will be tested.

A row contains `ablation: A<n>`, where A<n> is a row of notes/ABLATIONS.md, or `ablation: none - <reason>`.
usage: check_decisions.py [--hook]    exit 0 = fine, 2 = rows without it (as a Stop hook this is shown to the agent)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parents[2]
ROW = re.compile(r"^\|\s*\d{4}-\d{2}-\d{2}\s*\|")
REFERENCE = re.compile(r"ablation:\s*(A\d+|none\s*[—–-]\s*\w)")
KNOWN = re.compile(r"^\|\s*(A\d+)\s*\|", re.M)
SHOWN_CHARS = 160


def problems(notes: str, ablations: str) -> List[str]:
    if "## Decisions" not in notes:
        return ["notes/NOTES.md has no section '## Decisions'"]
    section = notes.split("## Decisions", 1)[1].split("\n## ", 1)[0]
    known, found = set(KNOWN.findall(ablations)), []
    for row in filter(ROW.match, section.splitlines()):
        reference = REFERENCE.search(row)
        if reference is None:
            found.append(f"no `ablation: A<n>` or `ablation: none - <reason>`: {row[:SHOWN_CHARS]}")
        elif reference[1].startswith("A") and reference[1] not in known:
            found.append(f"{reference[1]} is not a row of notes/ABLATIONS.md: {row[:SHOWN_CHARS]}")
    return found


def main() -> int:
    if "--hook" in sys.argv and json.loads(sys.stdin.read() or "{}").get("stop_hook_active"):
        return 0  # said once already; do not hold the session in a loop
    notes, ablations = ROOT / "notes" / "NOTES.md", ROOT / "notes" / "ABLATIONS.md"
    if not notes.is_file():
        return 0
    found = problems(notes.read_text(encoding="utf-8"), ablations.read_text(encoding="utf-8") if ablations.is_file() else "")
    if found:
        print("Decisions without an ablation entry (add a row to notes/ABLATIONS.md and name it, or write "
              "`ablation: none - <reason>`):\n- " + "\n- ".join(found), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
