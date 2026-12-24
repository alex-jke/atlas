#!/usr/bin/env python3
"""Notification hook: log that a session waits for input, so the watchdog can tell the user when nobody is watching."""
import json
import sys
import time

import _atlas  # noqa: F401
from atlas import sessions

KEEP_LINES = 200

if __name__ == "__main__":
    try:
        event = json.loads(sys.stdin.read() or "{}")
        log = sessions.waiting_log()
        log.parent.mkdir(parents=True, exist_ok=True)
        lines = log.read_text(encoding="utf-8").splitlines()[-KEEP_LINES:] if log.exists() else []
        lines.append(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {event.get('session_id', '?')} {event.get('cwd', '?')}")
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - a hook must never disturb the session
        print(f"waiting: {exc}", file=sys.stderr)
