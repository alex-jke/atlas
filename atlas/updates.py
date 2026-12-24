"""Outgoing updates (email, page upload, chat): a queue with a review window. Atlas itself never holds a password.

`updates.command` is your own way to deliver one file, e.g. ["my-mail-script", "{file}", "{title}"]. An update is sent
when you approve it, or after the review window if `updates.auto_send` is on (off by default).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List

from . import config, core, secrets

SEND_TIMEOUT_S = 120


def _folder() -> Path:
    return core.state_dir() / "updates"


def items() -> List[Dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(_folder().glob("*/meta.json"))]


def _save(item: Dict[str, Any]) -> None:
    (_folder() / item["id"] / "meta.json").write_text(json.dumps(item, indent=1), encoding="utf-8")


def queue(file: Path, title: str, checked: str) -> Dict[str, Any]:
    """`checked` says who verified the content and how; an unchecked update is not queued."""
    config.require("updates")
    if not checked.strip():
        raise ValueError("queue needs --checked \"...\": say who checked the numbers and claims, and against what")
    if secrets.is_secret_file(str(file)) or secrets.has_token(file.read_text(encoding="utf-8", errors="ignore")):
        raise ValueError(f"{file} looks like it contains a secret; not queued")
    for old in items():
        if old["status"] == "pending" and old["title"] == title:
            _save({**old, "status": "superseded"})
    now = time.time()
    ident = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    while (_folder() / ident).exists():
        ident += "x"
    (_folder() / ident).mkdir(parents=True)
    name = re.sub(r"[/:\\]", "-", title).strip() + file.suffix
    shutil.copy(file, _folder() / ident / name)
    item = {"id": ident, "file": name, "title": title, "checked": checked, "status": "pending",
            "send_after": now + float(config.load()["updates"]["review_hours"]) * 3600}
    _save(item)
    return item


def _send(item: Dict[str, Any]) -> None:
    command = config.load()["updates"]["command"]
    if not command:
        raise ValueError("updates.command is empty: Atlas has no way to deliver the update")
    path = str(_folder() / item["id"] / item["file"])
    command = config.fill_command("updates.command", command, {"file": path, "title": item["title"]})
    _save({**item, "status": "sending"})  # first: a crash while sending must not lead to a second message
    result = subprocess.run(command, capture_output=True, text=True, timeout=SEND_TIMEOUT_S)
    if result.returncode != 0:
        _save({**item, "status": "held"})
        raise ValueError(f"{item['id']}: the command failed, the update is held: {result.stderr.strip()[-200:]}")
    _save({**item, "status": "sent", "sent_at": time.time()})


def decide(ident: str, approve: bool) -> str:
    config.require("updates")
    item = next((i for i in items() if i["id"] == ident), None)
    if item is None or item["status"] not in ("pending", "held"):
        raise ValueError(f"{ident} is not a pending or held update")
    if approve:
        _send(item)
        return "sent"
    _save({**item, "status": "held"})
    return "held"


def send_due() -> List[Dict[str, Any]]:
    due = [i for i in items() if i["status"] == "pending" and i["send_after"] <= time.time()]
    for item in due:
        _send(item)
    return due
