#!/usr/bin/env python3
"""SessionStart hook of a project: list the hub messages nobody has answered yet. Prints nothing when there are none.

usage: inbox.py PROJECT_ID   (the hook input on stdin names the folder)
"""
import json
import os
import sys
from pathlib import Path

import _atlas  # noqa: F401
from atlas import core

MAX_LISTED = 12


def text(project_id: str, path: Path) -> str:
    waiting = core.open_messages(project_id, path)
    if not waiting:
        return ""
    lines = [f"Hub inbox: {len(waiting)} open message(s) in .claude/hub/inbox/. Handle them with the `hub` skill:"]
    lines += [f"- [{d.get('type') or '?'}] {d.get('title')} ({d.path.name})" + (" (deferred)" if answer else "")
              for d, answer in waiting[-MAX_LISTED:]]
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        event = json.loads(sys.stdin.read() or "{}")
        found = text(sys.argv[1], Path(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or "."))
        if found:
            print(found)
    except Exception as exc:  # noqa: BLE001 - a hook must never block the session
        print(f"inbox: {exc}", file=sys.stderr)
