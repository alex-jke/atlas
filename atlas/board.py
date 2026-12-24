"""Shared board: which project uses which server (and GPUs) until when.

Lives in ~/.cache/atlas because a sandboxed project can be allowed to write there. It is not a lock on the machines and
does not replace the way you agree with other people who use them; it keeps your own projects from colliding.
"""
from __future__ import annotations

import csv
import datetime
import fcntl
import json
import time
from contextlib import contextmanager
from typing import Dict, Iterator, List

from . import config

ALL_GPUS = "all"
LOG_FIELDS = ["t", "action", "server", "project", "gpus", "until", "purpose"]


def folder():
    path = config.cache()
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_path():
    return folder() / "board-log.csv"


@contextmanager
def _locked() -> Iterator[Dict]:
    board_path = folder() / "board.json"
    with (folder() / "board.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        board = json.loads(board_path.read_text()) if board_path.exists() else {"claims": []}
        yield board
        tmp = board_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(board, indent=1) + "\n")
        tmp.replace(board_path)


def _log(action: str, claim_: Dict) -> None:
    path = log_path()
    new = not path.exists()
    with path.open("a", newline="") as handle:
        writer = csv.DictWriter(handle, LOG_FIELDS, extrasaction="ignore", lineterminator="\n")
        if new:
            writer.writeheader()
        writer.writerow({**claim_, "t": round(time.time(), 3), "action": action,
                         "purpose": " ".join(claim_.get("purpose", "").split())})


def _overlap(a: str, b: str) -> bool:
    if ALL_GPUS in (a, b):
        return True
    return bool({g.strip() for g in a.split(",")} & {g.strip() for g in b.split(",")})


def parse_until(until: str, hours: float, now: float) -> int:
    if until:
        return int(datetime.datetime.fromisoformat(until).timestamp())  # naive = local time
    return int(now + hours * 3600)


def _prune(board: Dict, now: float) -> None:
    for old in [c for c in board["claims"] if c["until"] <= now]:
        _log("expired", old)
        board["claims"].remove(old)


def claim(server: str, project: str, gpus: str, until: int, purpose: str, force: bool = False,
          now: float = 0.0) -> List[Dict]:
    """Records the claim and returns [], or returns the other projects' clashing claims and records nothing."""
    now = now or time.time()
    if until <= now:
        raise ValueError("the claim would end in the past")
    with _locked() as board:
        _prune(board, now)
        clashes = [c for c in board["claims"] if c["server"] == server and c["project"] != project
                   and _overlap(c["gpus"], gpus)]
        if clashes and not force:
            return clashes
        board["claims"] = [c for c in board["claims"] if not (c["server"] == server and c["project"] == project)]
        new = {"server": server, "project": project, "gpus": gpus, "since": int(now), "until": until, "purpose": purpose}
        board["claims"].append(new)
        _log("forced" if clashes else "claim", new)
        return []


def release(server: str, project: str) -> int:
    with _locked() as board:
        gone = [c for c in board["claims"] if c["server"] == server and c["project"] == project]
        for c in gone:
            _log("release", c)
            board["claims"].remove(c)
        return len(gone)


def active(now: float = 0.0) -> List[Dict]:
    now = now or time.time()
    with _locked() as board:
        _prune(board, now)
        return sorted(board["claims"], key=lambda c: (c["server"], c["until"]))


def events(since: float) -> List[Dict]:
    path = log_path()
    if not path.exists():
        return []
    with path.open(newline="") as handle:
        return [row for row in csv.DictReader(handle) if float(row["t"] or 0) > since]


def when(epoch: float) -> str:
    return time.strftime("%a %Y-%m-%d %H:%M", time.localtime(epoch))


def fmt(c: Dict) -> str:
    return f"{c['server']:<12} gpus {c['gpus']:<6} {c['project']:<16} until {when(c['until'])}  {c['purpose']}"
