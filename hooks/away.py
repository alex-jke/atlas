#!/usr/bin/env python3
"""PermissionRequest and PreToolUse hook: refuses prompts and questions while the user is away (`atlas away on`)."""
import json
import sys

import _atlas  # noqa: F401
from atlas import away

if __name__ == "__main__":
    try:
        event = json.loads(sys.stdin.read() or "{}")
        answer = away.decide(event)
        if answer:
            print(json.dumps(answer))
            away.record(event)
    except Exception as exc:  # noqa: BLE001 - a hook must never disturb the session
        print(f"away: {exc}", file=sys.stderr)
