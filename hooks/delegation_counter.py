#!/usr/bin/env python3
"""Counts the main agent's Edit/Write/Bash/Read calls per user prompt and reminds it to delegate long stretches.

Register it for UserPromptSubmit (resets the count) and PostToolUse (counts). Calls made inside subagents carry
`agent_id` and are ignored. Optional: forced delegation can also cost more than it saves
(kb: lesson.judge-delegation-by-cost), so measure before you keep it.
"""
import json
import os
import re
import sys
from pathlib import Path
from typing import Optional

import _atlas  # noqa: F401
from atlas import config

THRESHOLD = 12
COUNTED = {"Edit", "Write", "NotebookEdit", "Bash", "Read"}
REMINDER = ("{count} edit/bash/read calls by the main agent in this prompt. If a long mechanical stretch is left, hand "
            "it to a cheaper subagent with an exact brief; if this is nearly done, just finish.")


def handle(event: dict, folder: Path) -> Optional[dict]:
    path = folder / (re.sub(r"[^A-Za-z0-9_-]", "", str(event["session_id"])) + ".json")
    if event["hook_event_name"] == "UserPromptSubmit":
        count = 0
    elif "agent_id" in event or event.get("tool_name") not in COUNTED:
        return None
    else:
        count = (json.loads(path.read_text())["count"] if path.exists() else 0) + 1
    folder.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"count": count}))
    os.replace(tmp, path)
    if count == 0 or count % THRESHOLD:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": REMINDER.format(count=count)}}


if __name__ == "__main__":
    try:
        found = handle(json.load(sys.stdin), config.cache() / "delegation")
        if found:
            print(json.dumps(found))
    except Exception as exc:  # noqa: BLE001 - exit 1 is a non-blocking hook error: the tool call proceeds
        print(f"delegation_counter: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
