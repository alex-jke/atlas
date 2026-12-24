#!/usr/bin/env python3
"""UserPromptSubmit hook: say when the context is big enough to hand over and clear.

Long sessions are the largest cost: every call re-reads the whole context. Silent below the threshold
(context_nudge_k in the config, default 110 thousand tokens) and on any problem.
"""
import json
import sys
from pathlib import Path
from typing import Optional

import _atlas  # noqa: F401
from atlas import config, transcripts


def nudge(event: dict, threshold_k: int) -> Optional[dict]:
    path = Path(event.get("transcript_path") or "")
    if not path.is_file():
        return None
    tokens = transcripts.last_context(path)
    if not tokens or tokens < threshold_k * 1000:
        return None
    text = (f"Context is {tokens // 1000}k tokens (threshold {threshold_k}k). At the next natural break, write the "
            "handover and tell the user it is time to /clear; do not start a new large task in this session.")
    return {"systemMessage": f"context {tokens // 1000}k: handover + /clear at the next break",
            "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}


if __name__ == "__main__":
    try:
        found = nudge(json.load(sys.stdin), int(config.load()["context_nudge_k"]))
        if found:
            print(json.dumps(found))
    except Exception as exc:  # noqa: BLE001 - a hook must never block the prompt
        print(f"context_nudge: {exc}", file=sys.stderr)
