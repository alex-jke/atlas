"""Watchdog, run every 15 minutes by the scheduler (atlas/schedule.py).

(a) A background session that waits for input for some minutes: one notification per wait, plus a notice the hub reads.
(b) A new outbox message with `type: question`: the same.
(c) Optional (watchdog.auto_clear, off by default): an idle session with a large context, whose project lists `clear`
    in dispatch_tasks, gets `atlas clear`. At most one per run. Interactive sessions are never touched.
(d) Updates past their review window are sent, if updates.auto_send is on.
Every action goes to local/state/watchdog.log. `--dry-run` prints the plan and changes nothing.
"""
from __future__ import annotations

import datetime
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, core, docs, notices, notify, sessions, updates

QUESTION_FIRST_LOOK_S = 3600  # first run: only questions from the last hour are new
CLEAR_RETRY_S = 6 * 3600


def log(line: str) -> None:
    with (core.state_dir() / "watchdog.log").open("a", encoding="utf-8") as handle:
        handle.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M} {line}\n")


def plan(rows: List[Dict[str, Any]], clear_ok: Dict[str, bool], waiting_text: str, waiting_mtime: float,
         told: Dict[str, float], failed_clears: Dict[str, float], limits: Dict[str, Any], now: float) -> Dict[str, Any]:
    """{"waits": rows to tell the user about, "clear": at most one row, "told": new state}.

    A wait is identified by the transcript's change time when it was reported: once the session has worked again, the
    next wait is reported again, and a session that stopped waiting is forgotten. A line of the Notification hook counts
    only if the log changed after the transcript, so an old line does not report forever."""
    waits, clear, still = [], [], {}
    for row in rows:
        if row["kind"] != "background" or not row["id"] or not row["alive"]:
            continue
        key, idle = row["sessionId"] or row["id"], row["idle_min"] or 0
        blocked = row["status"] == "idle" and row["state"] == "blocked"
        hooked = bool(row["sessionId"]) and row["sessionId"] in waiting_text and waiting_mtime >= (row["mtime"] or 0)
        if blocked or hooked:
            if idle >= limits["wait_min"]:
                if key not in told or told[key] != row["mtime"]:
                    waits.append(row)
                still[key] = row["mtime"]
            continue
        if (limits["auto_clear"] and not clear and row["status"] == "idle" and clear_ok.get(row["project"], False)
                and (row["ctx"] or 0) >= limits["clear_context_k"] and idle >= limits["clear_idle_min"]
                and now - failed_clears.get(row["id"], 0) > CLEAR_RETRY_S):
            clear.append(row)
    return {"waits": waits, "clear": clear, "told": still}


def gather() -> List[Dict[str, Any]]:
    projects = core.project_paths(with_hub=True)
    rows = []
    for s in sessions.listing():
        found = sessions.facts(s)
        rows.append({"id": s.get("id"), "sessionId": s.get("sessionId"), "name": s.get("name") or "?",
                     "project": sessions.project_of(s.get("cwd", ""), projects), "kind": s.get("kind"),
                     "status": s.get("status"), "state": s.get("state"), "alive": found["alive"], "ctx": found["ctx"],
                     "idle_min": found["idle_min"], "mtime": found["mtime"]})
    return rows


def questions() -> List[Dict[str, Any]]:
    found = []
    for pid, path in core.project_paths().items():
        for file in core.markdown_files(path / core.MAIL_FOLDER / "outbox"):
            try:
                doc = docs.read(file)
                if doc.get("type") == "question":
                    found.append({"key": f"{pid}/{file.name}", "project": pid, "path": str(file),
                                  "mtime": file.stat().st_mtime, "title": doc.get("title") or file.name})
            except docs.FormatError:
                continue  # `atlas collect` reports broken messages
    return found


def new_questions(found: List[Dict[str, Any]], seen: Optional[List[str]], now: float) -> List[Dict[str, Any]]:
    if seen is None:
        return [q for q in found if q["mtime"] >= now - QUESTION_FIRST_LOOK_S]
    return [q for q in found if q["key"] not in set(seen)]


def _tell(title: str, text: str) -> bool:
    ok, why = notify.push(title, text)
    log(f"notification {'sent' if ok else 'FAILED (' + why + ')'}: {title}: {text}")
    return ok


def _notice(text: str) -> None:
    """The hub reads it at the user's next prompt, also when the notification failed."""
    try:
        notices.post("watchdog", core.HUB, text[:notices.MAX_CHARS])
    except (OSError, ValueError) as exc:
        log(f"notice FAILED ({exc}): {text}")


def _load_state(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text()) if path.exists() else {}
    except ValueError:
        log(f"{path.name} was unreadable, starting fresh")
        return {}


def run(dry: bool, rows: Optional[List[Dict[str, Any]]] = None) -> int:
    now, limits = time.time(), config.load()["watchdog"]
    path = core.state_dir() / "watchdog.json"
    state = _load_state(path)
    failed_clears = state.get("failed_clears", {})
    rows = gather() if rows is None else rows
    clear_ok = {pid: core.may_dispatch(p, "clear") for pid, p in core.load_projects().items()}
    waiting = sessions.waiting_log()
    todo = plan(rows, clear_ok, sessions.waiting_text(), waiting.stat().st_mtime if waiting.exists() else 0.0,
                state.get("told", {}), failed_clears, limits, now)
    asked = questions()
    fresh = new_questions(asked, state.get("questions_seen"), now)
    if dry:
        for row in todo["waits"]:
            print(f"would tell: {row['project']} {row['name']} ({row['id']}) waits for input")
        for q in fresh:
            print(f"would tell: {q['project']} asks: {q['title']}")
        for row in todo["clear"]:
            print(f"would clear: {row['project']} {row['name']} ({row['id']}), ctx {row['ctx']}k")
        if not (todo["waits"] or fresh or todo["clear"]):
            print("nothing to do")
        return 0
    noticed = state.get("noticed", {})
    for row in todo["waits"]:
        key = row["sessionId"] or row["id"]
        text = f"{row['project']} session {row['name']} waits for input. Open it: claude attach {row['id']}"
        if noticed.get(key) != row["mtime"]:
            _notice(text)
            noticed[key] = row["mtime"]
        if not _tell("Session waits for input", text) and config.load()["notify"]["method"] != "none":
            todo["told"].pop(key, None)  # try the notification again next run; the notice is not repeated
    for q in fresh:
        text = f"{q['project']} asks: {q['title']} ({q['path']})"
        _notice(text)
        _tell(f"Question from {q['project']}", text)
    for row in todo["clear"]:
        try:
            code = sessions.clear(row["id"])
        except Exception as exc:  # noqa: BLE001 - recorded and reported below; the state must still be saved
            log(f"clear raised {type(exc).__name__}: {exc}")
            code = -1
        if code != 0:
            failed_clears[row["id"]] = now
        if code != 2:  # 2 = refused, e.g. it became busy
            _tell("Session cleared" if code == 0 else "Clearing a session FAILED", f"{row['project']} {row['name']}")
    if config.enabled("updates") and config.load()["updates"]["auto_send"]:
        for item in updates.send_due():
            _tell("Update sent", item["title"])
    alive = {r["sessionId"] or r["id"] for r in rows if r["alive"]}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"told": todo["told"], "failed_clears": failed_clears,
                               "noticed": {k: v for k, v in noticed.items() if k in alive},
                               "questions_seen": sorted({q["key"] for q in asked} | set(state.get("questions_seen") or [])),
                               "last_run": now}))
    tmp.replace(path)
    return 0
