"""Away mode: while the user is away, permission prompts and questions are refused, so no session waits for an answer.

It never approves anything. When it is off or its time is over, it does nothing and prompts appear as usual. It also refuses
prompts the user could have answered from a phone. The two hooks belong in the user's own Claude settings, because every
session has to obey them; `atlas away install` shows the change before it makes it.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, detect, guard, onboard

MAX_HOURS = 120.0
QUESTION_TOOLS = ("AskUserQuestion", "ExitPlanMode")
SCRIPT = "away.py"
COMMAND = re.compile(r'^if \[ -f "([^"]*)" \]; then "([^"]*)" "([^"]*)"; fi$')  # what onboard.hook_group writes
REFUSED = ("The user is away, so nobody can answer a permission prompt: this was refused. Do not retry it or reach the same "
           "effect another way. Skip it, note it for the user in your report, and continue with other work.")
QUESTION = ("The user is away, so nobody can answer: this was refused. Write the question or plan into your report or outbox "
            "(type: question) and continue with what does not depend on it.")


def _flag() -> Path:
    return config.local() / "state" / "away"  # not in the cache: sandboxed projects can write there


def _log() -> Path:
    return config.local() / "state" / "away-refused.log"


def until() -> float:
    """End of the absence, or 0 when the user is here."""
    try:
        end = float(_flag().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0.0
    return end if end > time.time() else 0.0


def decide(event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The hook's answer: a refusal, or None to leave everything as it is."""
    name, question = event.get("hook_event_name"), event.get("tool_name") in QUESTION_TOOLS
    if not until():
        return None
    if name == "PermissionRequest":
        return {"hookSpecificOutput": {"hookEventName": name, "decision": {
            "behavior": "deny", "message": QUESTION if question else REFUSED}}}
    if name == "PreToolUse" and question:
        return {"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "deny",
                                       "permissionDecisionReason": QUESTION}}
    return None


def record(event: Dict[str, Any]) -> None:
    """Time, folder and tool only: the text of a command may hold a secret."""
    with _log().open("a", encoding="utf-8") as handle:
        handle.write(f"{time.strftime('%Y-%m-%d %H:%M')}\t{event.get('cwd')}\t{event.get('tool_name')}\n")


def refused() -> List[str]:
    return _log().read_text(encoding="utf-8").splitlines() if _log().exists() else []


def user_settings() -> List[Path]:
    """settings.json of every Claude config folder: people with two accounts have two, and all sessions have to obey."""
    folders = [config.claude_config_dir(), *(Path(d).expanduser() for d in detect.config_dirs())]
    return list({(f / "settings.json").resolve(): f / "settings.json" for f in folders}.values())


def _hooks() -> Dict[str, Any]:
    return {"PermissionRequest": [onboard.hook_group(SCRIPT)],
            "PreToolUse": [{"matcher": "|".join(QUESTION_TOOLS), **onboard.hook_group(SCRIPT)}]}


def _is_ours(hook: Dict[str, Any]) -> bool:
    """Written by Atlas, wherever it lay at that time."""
    return bool(re.match(r'if \[ -f "[^"]*/hooks/away\.py" \]; then ', str(hook.get("command", ""))))


def _without_ours(groups: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for group in groups:
        kept = [h for h in group.get("hooks", []) if not _is_ours(h)]
        if kept or not group.get("hooks"):
            out.append({**group, "hooks": kept} if "hooks" in group else group)
    return out


def _works(group: Dict[str, Any], wanted: Dict[str, Any]) -> bool:
    """The hook of this Atlas for the same tools, under any Python that still exists: `atlas` may run in a virtual environment."""
    script = str(config.main_checkout() / "hooks" / SCRIPT)
    for hook in group.get("hooks", []) if group.get("matcher") == wanted.get("matcher") else []:
        found = COMMAND.match(str(hook.get("command", "")))
        if found and found[1] == found[3] == script and os.access(found[2], os.X_OK):
            return True
    return False


def missing() -> List[Path]:
    """Settings files without working hooks of this Atlas."""
    return [path for path in user_settings()
            if not all(any(_works(group, wanted) for group in guard.read_settings(path).get("hooks", {}).get(event, []))
                       for event, groups in _hooks().items() for wanted in groups)]


def _back_up(path: Path) -> None:
    """A new file each time: an older backup may be the only copy of the user's original."""
    stem = f"{path.name}.atlas-bak-{time.strftime('%Y%m%d-%H%M%S')}"
    target, number = path.with_name(stem), 1
    while target.exists():
        number += 1
        target = path.with_name(f"{stem}-{number}")
    shutil.copy2(path, target)


def _set_hooks_in(path: Path, on: bool, do_it: bool) -> str:
    settings = guard.read_settings(path)
    before = json.dumps(settings)
    hooks = {event: _without_ours(groups) for event, groups in settings.get("hooks", {}).items()}
    for event, groups in (_hooks() if on else {}).items():
        hooks[event] = hooks.get(event, []) + groups
    hooks = {event: groups for event, groups in hooks.items() if groups}
    if hooks:
        settings["hooks"] = hooks
    else:
        settings.pop("hooks", None)
    if json.dumps(settings) == before:
        return f"nothing to change in {path}"
    if do_it:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            _back_up(path)
        path.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return f"{'add' if on else 'remove'} the PermissionRequest and PreToolUse hooks of away mode: {path}"


def set_hooks(on: bool, do_it: bool) -> List[str]:
    """Add or remove the two hooks in the user's Claude settings; without do_it only say what would change."""
    return [_set_hooks_in(path, on, do_it) for path in user_settings()]


def start(hours: float) -> None:
    config.require("away")
    if not (math.isfinite(hours) and 0 < hours <= MAX_HOURS):
        raise ValueError(f"hours must be above 0 and at most {MAX_HOURS:g}")
    without = missing()
    if without:
        raise ValueError(f"the hooks are not in {', '.join(map(str, without))}, so sessions there would still wait. First: "
                         "atlas away install --apply")
    _log().parent.mkdir(parents=True, exist_ok=True)
    _log().unlink(missing_ok=True)
    _flag().write_text(str(time.time() + hours * 3600), encoding="utf-8")


def stop() -> None:
    _flag().unlink(missing_ok=True)


def status() -> List[str]:
    end = until()
    lines = [f"away until {time.strftime('%a %Y-%m-%d %H:%M', time.localtime(end))}" if end else "not away"]
    if refused():
        lines += [f"refused ({_log()}):", *(f"  {line}" for line in refused())]
    return lines
