#!/usr/bin/env python3
"""Stop hook: catch a final message that asks the user questions and also tells them to /clear.

Clearing would lose the answers. The message is already shown, so the hook makes Claude continue once with a short
correction. Silent otherwise; it never fails the stop.
"""
import json
import re
import sys
from typing import Iterator, Optional

CLEAR = re.compile(r"(^|\s)/clear\b|\bclear (this|the|your) (session|context)\b", re.I)
MIN_QUESTION_CHARS = 15


def prose(text: str) -> Iterator[str]:
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            yield line.strip()


def verdict(event: dict) -> Optional[dict]:
    if event.get("stop_hook_active"):
        return None
    lines = list(prose(event.get("last_assistant_message") or ""))
    asks = any(line.endswith("?") and len(line) > MIN_QUESTION_CHARS for line in lines)
    if not asks or not any(CLEAR.search(line) for line in lines):
        return None
    return {"decision": "block", "reason": (
        "Your last message asks the user questions and suggests /clear; clearing would lose the answers. Add one short "
        "line now: 'Do not clear yet: answer the questions above first; I will put your answers in the handover and "
        "then say when to clear.' Nothing else.")}


if __name__ == "__main__":
    try:
        found = verdict(json.load(sys.stdin))
        if found:
            print(json.dumps(found))
    except Exception as exc:  # noqa: BLE001 - a hook must never block the stop
        print(f"clear_question_guard: {exc}", file=sys.stderr)
