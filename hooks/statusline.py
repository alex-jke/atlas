#!/usr/bin/env python3
"""Status line: project progress, plan usage with pace, context size, board claims. Also logs the plan usage.

usage: statusline.py PROJECT_ID   Input: Claude Code's status line JSON on stdin. `rate_limits` is there only on plans
that have limits, and only after the first reply; without it the line shows what the session cost. No tokens, no
credentials, no network.
"""
import csv
import json
import os
import sys
import time
from pathlib import Path

import _atlas  # noqa: F401
from atlas import board, config, usage

BAR_FULL, BAR_EMPTY = "▰", "▱"


def as_dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def reading(status: dict) -> dict:
    limits = as_dict(status.get("rate_limits"))
    five, week = as_dict(limits.get("five_hour")), as_dict(limits.get("seven_day"))
    return {"five_pct": five.get("used_percentage"), "five_reset": five.get("resets_at"),
            "week_pct": week.get("used_percentage"), "week_reset": week.get("resets_at")}


def log_reading(row: dict, session: str, project: str, now: float) -> None:
    """One line whenever this session reports something new; `atlas budget` reads it."""
    if row["week_pct"] is None or row["week_reset"] is None:
        return
    path = usage.history_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    cells = {**{k: "" if v is None else v for k, v in row.items()}, "account": usage.account(), "session": session,
             "project": project}
    marker = path.parent / "last" / "".join(c for c in session if c.isalnum() or c == "-")[:64]
    text = json.dumps(cells, sort_keys=True)
    if marker.is_file() and marker.read_text() == text:
        return
    new = not path.exists()
    with path.open("a", newline="") as handle:
        writer = csv.DictWriter(handle, usage.HISTORY_FIELDS, lineterminator="\n")
        if new:
            writer.writeheader()
        writer.writerow({"t": int(now), **cells})
    marker.parent.mkdir(exist_ok=True)
    marker.write_text(text)


def clock(epoch: float) -> str:
    return time.strftime("%a %H:%M", time.localtime(epoch))


def usage_part(row: dict, status: dict, now: float) -> str:
    parts = []
    if row["five_pct"] is not None:
        parts.append(f"5h {float(row['five_pct']):.0f}%")
    if row["week_pct"] is not None and row["week_reset"] is not None:
        over, empty = usage.pace(float(row["week_pct"]), float(row["week_reset"]), now)
        parts.append(f"week {float(row['week_pct']):.0f}% (pace {over:+.0f}, resets {clock(float(row['week_reset']))})"
                     + (f" empty {clock(empty)}!" if empty < float(row["week_reset"]) else ""))
    cost = as_dict(status.get("cost")).get("total_cost_usd")
    if not parts and isinstance(cost, (int, float)):
        parts.append(f"session ${cost:.2f}")
    return " · ".join(parts) or "usage n/a"


def context_part(status: dict) -> str:
    tokens = as_dict(status.get("context_window")).get("total_input_tokens")
    if not isinstance(tokens, (int, float)) or tokens <= 0:
        return ""
    big = tokens >= int(config.load()["context_nudge_k"]) * 1000
    return f"ctx {int(tokens) // 1000}k" + (" → hand over + /clear" if big else "")


def progress_part(project: Path) -> str:
    """notes/progress.json: {"phases": [{"id", "name", "state"}], "steps": [{"name", "state"}], "now": "..."}"""
    path = project / "notes" / "progress.json"
    if not path.is_file():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        phases = " ".join(p["id"] + "✓" if p["state"] == "done" else f"[{p['id']} {p['name']}]"
                          if p["state"] == "active" else p["id"] for p in data["phases"])
        done = sum(s["state"] == "done" for s in data["steps"])
        total = len(data["steps"])
    except (ValueError, KeyError, TypeError):
        return "notes/progress.json is unreadable"
    return f"{phases}  {BAR_FULL * done}{BAR_EMPTY * (total - done)} {done}/{total}  now: {data.get('now', '')}"


def board_part() -> str:
    if not config.enabled("board"):
        return ""
    return " ".join(f"{c['server']}:{c['project']}" for c in board.active())


def main() -> None:
    try:
        status = as_dict(json.loads(sys.stdin.read() or "{}"))
    except ValueError:
        status = {}
    project_id = sys.argv[1] if len(sys.argv) > 1 else "hub"
    folder = Path(as_dict(status.get("workspace")).get("project_dir") or os.environ.get("CLAUDE_PROJECT_DIR") or ".")
    row, now = reading(status), time.time()
    warning = ""
    try:
        log_reading(row, str(status.get("session_id") or "unknown"), project_id, now)
    except OSError as exc:
        warning = f"usage log not writable ({exc.strerror})"
    progress = progress_part(folder)
    if progress:
        print(progress)
    print(" · ".join(p for p in (usage_part(row, status, now), context_part(status), board_part(), warning) if p))


if __name__ == "__main__":
    main()
