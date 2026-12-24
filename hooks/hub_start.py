#!/usr/bin/env python3
"""SessionStart hook of the hub: the handover, plus alarms for things that otherwise fail silently."""
import datetime
import sys

import _atlas  # noqa: F401
from atlas import config, core, feedback, overview, staleness

REVIEW_MAX_DAYS = 8


def lines() -> list:
    if not config.exists():
        return ["Atlas is not set up yet. Offer to run the `setup` skill (or the user runs `bin/atlas setup`)."]
    out = []
    handover = core.hub_handover()
    if handover.exists():
        out += ["Hub handover (local/reports/HANDOVER.md):", handover.read_text(encoding="utf-8")]
        out += ["ALARM: " + problem for problem in staleness.check_handover(handover)]
    if config.enabled("weekly_review"):
        from atlas import weekly
        late = weekly.overdue(REVIEW_MAX_DAYS)
        if late:
            out.append(f"ALARM: {late}. Tell the user; do not start it unasked.")
    desk = core.reports_dir() / "desk.md"
    if desk.exists():
        _, old = overview.desk_counts(desk.read_text(encoding="utf-8"), datetime.date.today())
        if old:
            out.append(f"Desk: {old} rows older than 7 days. Before quoting one, check newer records (handover, inboxes, "
                       "git) for whether it is already closed.")
    question = feedback.due()
    return [*out, question] if question else out


if __name__ == "__main__":
    try:
        found = lines()
        if found:
            print("\n".join(found))
    except Exception as exc:  # noqa: BLE001 - a hook must never block the session
        print(f"hub_start: {exc}", file=sys.stderr)
