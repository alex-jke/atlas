"""No stale state: the hub handover holds current state only; inbox mail stays open until an outbox answers it."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List

LIMIT_BYTES = 4096
ANSWER = re.compile(r"^\W*inbox\s+`?([\w.-]+\.md)`?\s*:\s*\**(applied|declined|later)\b", re.M | re.I)
FINAL = ("applied", "declined")


def check_handover(path: Path) -> List[str]:
    """Problems of the hub handover; none when the file is missing."""
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    out = []
    size = len(text.encode("utf-8"))
    if size > LIMIT_BYTES:
        out.append(f"{path.name}: {size} bytes > {LIMIT_BYTES}: move old text to reports/handover-archive/, rewrite")
    states = len(re.findall(r"^## State\b", text, re.M))
    if states != 1:
        out.append(f"{path.name}: needs exactly one '## State' section, has {states}")
    section = ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        elif section == "Open" and line.startswith("- ") and not ("| check:" in line and "| as of " in line):
            out.append(f"{path.name}: open item without '| check:' and '| as of': {line[:60]}")
    return out


def answers(outboxes: List[Path]) -> Dict[str, str]:
    """{inbox file name: applied|declined|later} from 'inbox <file>: <status>' lines; applied/declined is final."""
    found: Dict[str, str] = {}
    files = [f for box in outboxes if box.is_dir() for f in box.glob("*.md")]
    for f in sorted(files, key=lambda p: p.name):
        for name, status in ANSWER.findall(f.read_text(encoding="utf-8", errors="replace")):
            if found.get(name) not in FINAL:
                found[name] = status.lower()
    return found
