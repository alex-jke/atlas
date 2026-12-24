"""Tickets: one file per open piece of work the hub tracks (local/tickets/T0001.md)."""
from __future__ import annotations

import datetime
import re
from pathlib import Path
from typing import List

from . import config, docs

CLOSED = {"done", "declined"}
STATUSES = {"open", "in-progress", "blocked"} | CLOSED


def folder() -> Path:
    return config.local() / "tickets"


def load() -> List[docs.Doc]:
    return [docs.read(p) for p in sorted(folder().glob("T*.md"))]


def new(title: str, owner: str, priority: str, body: str) -> Path:
    folder().mkdir(parents=True, exist_ok=True)
    number = max([int(m[1]) for p in folder().glob("T*.md") if (m := re.match(r"T(\d+)$", p.stem))], default=0) + 1
    path = folder() / f"T{number:04d}.md"
    path.write_text(docs.header({"id": path.stem, "title": title, "owner": owner, "status": "open",
                                 "priority": priority, "created": datetime.date.today().isoformat()}) + body + "\n",
                    encoding="utf-8")
    return path


def set_status(ident: str, status: str, note: str) -> Path:
    """A closing note is required: it names the evidence, so nobody has to ask again whether it is really done."""
    if status not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(sorted(STATUSES))}")
    if status in CLOSED and not note.strip():
        raise ValueError("closing a ticket needs --note with the evidence (a command output, a commit, a decision)")
    path = folder() / f"{ident}.md"
    if not path.is_file():
        raise ValueError(f"no ticket {ident}")
    text = re.sub(r"^status: .*$", f"status: {status}", path.read_text(encoding="utf-8"), count=1, flags=re.M)
    if note.strip():
        text = text.rstrip() + f"\n\n{datetime.date.today()} {status}: {note.strip()}\n"
    path.write_text(text, encoding="utf-8")
    return path
