"""Notices between projects: short facts one project learns that change another project's plans.

A project posts a notice; the sessions of the others see it at their next prompt through a hook, also when no session
was running at the time. Changes on the board show up the same way. Facts only: decisions and approvals are given by
the user in each project's own session.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Dict, List

from . import board, core, secrets

MAX_CHARS = 400
FIRST_LOOK_S = 86400  # a reader without a seen mark gets the last day
SEEN_KEEP_S = 7 * 86400


def _path() -> Path:
    return board.folder() / "notices.jsonl"


def public_only(project: str) -> bool:
    """Whether only public text may reach the project; an unknown one counts as public. The hub reads everything."""
    entry = core.load_projects().get(project)
    return project != core.HUB and (entry is None or entry.get("accepts") != "private")


def post(sender: str, to: str, text: str, now: float = 0.0, scope: str = "private") -> Dict:
    """A private notice to `all` reaches only the projects that accept private text."""
    text = " ".join(text.split())
    if not text or len(text) > MAX_CHARS:
        raise ValueError(f"a notice must have 1 to {MAX_CHARS} characters, this one has {len(text)}")
    if secrets.has_token(text):
        raise ValueError("the notice looks like it contains a secret; point to where it lives instead")
    if scope != "public" and to != "all" and public_only(to):
        raise ValueError(f"{to} accepts only public text. If this could stand in a public repository, add --scope public")
    notice = {"t": round(now or time.time(), 3), "from": sender, "to": to, "scope": scope, "text": text}
    with _path().open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(notice) + "\n")
    return notice


def _posted(project: str, since: float) -> List[Dict]:
    out, limited = [], public_only(project)
    for line in _path().read_text(encoding="utf-8").splitlines() if _path().exists() else []:
        try:
            n = json.loads(line)
        except ValueError:
            continue
        if n["t"] > since and n["from"] != project and n["to"] in (project, "all") and not (limited and n.get("scope") != "public"):
            out.append(n)
    return out


def _board_events(project: str, since: float) -> List[Dict]:
    out, limited = [], public_only(project)
    for row in board.events(since):
        if row["project"] == project:
            continue
        if row["action"] in ("claim", "forced"):
            text = f"{row['server']} gpus {row['gpus']} claimed until {board.when(int(row['until']))}"
            text += "" if limited else f": {row['purpose']}"
        else:
            text = f"{row['server']} free ({row['action']} of the {row['project']} claim)"
        out.append({"t": float(row["t"]), "from": row["project"], "to": project, "text": "board: " + text})
    return out


def _seen_path(project: str, reader: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]", "", reader)[:64]
    return board.folder() / "seen" / (f"{project}-{safe}" if safe else project)


def read(project: str, reader: str = "", now: float = 0.0, mark: bool = True) -> List[Dict]:
    """Unseen notices for `project`, oldest first. Seen marks are per session, so two sessions both see a notice."""
    now = now or time.time()
    seen = _seen_path(project, reader)
    since = float(seen.read_text()) if seen.exists() else now - FIRST_LOOK_S
    items = sorted(_posted(project, since) + _board_events(project, since), key=lambda n: n["t"])
    if mark:
        seen.parent.mkdir(parents=True, exist_ok=True)
        # The newest item shown, not "now": an item posted while this one reads stays visible for the next read.
        seen.write_text(str(items[-1]["t"] if items else since))
        for old in seen.parent.iterdir():
            if old != seen and time.time() - old.stat().st_mtime > SEEN_KEEP_S:
                old.unlink()
    return items


def fmt(n: Dict) -> str:
    return f"[{board.when(n['t'])} from {n['from']}] {n['text']}"
