"""One question after a week of use: "Do you like Atlas?" Asked once, in an interactive hub session, never again.

The hook only hands Claude the question. Nothing here talks to GitHub, and no settings file allows the star command in
advance: Claude Code asks for permission when Claude runs it. Off: atlas setup --set feedback.ask=no
"""
from __future__ import annotations

import datetime
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from . import config, core

AFTER_DAYS = 7
ANSWERS = ("yes", "no")
INTERACTIVE_ENTRYPOINTS = ("cli", "claude-vscode", "claude-desktop")
REPO = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")


def _path() -> Path:
    return core.state_dir() / "feedback.json"


def _load() -> Dict[str, Any]:
    return json.loads(_path().read_text(encoding="utf-8")) if _path().exists() else {}


def _save(state: Dict[str, Any]) -> None:
    _path().write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")


def record_install(today: Optional[datetime.date] = None) -> None:
    """Keeps the first date: running the setup again does not start a new week."""
    state = _load()
    if "installed" not in state:
        _save({**state, "installed": (today or datetime.date.today()).isoformat()})


def interactive(env: Mapping[str, str]) -> bool:
    """False for background sessions and `claude -p`. Only CLAUDE_JOB_DIR is documented; in doubt nobody is asked."""
    return (env.get("CLAUDE_CODE_ENTRYPOINT") in INTERACTIVE_ENTRYPOINTS and not env.get("CLAUDE_JOB_DIR")
            and env.get("CLAUDE_CODE_SESSION_ATTENDED") != "0")


def _instructions(repo: str) -> str:
    text = ("Atlas has been in use for a week. Once in this session, after you have answered the user's first message, ask "
            "them: \"Do you like Atlas?\" (yes / no). Record the answer with `bin/atlas feedback yes` or `bin/atlas "
            "feedback no`. No answer is fine too. Never bring it up again.")
    if REPO.match(repo):
        text += (f" Only after a yes, ask separately: \"Shall I star {repo} on GitHub with your account?\" Only after an "
                 f"explicit yes to that second question run exactly `gh api -X PUT user/starred/{repo}`. If gh is missing "
                 f"or not logged in, give them the link instead: https://github.com/{repo}")
    return text


def due(env: Optional[Mapping[str, str]] = None, today: Optional[datetime.date] = None) -> str:
    """The text for the session start, or ''. Returning it marks the question as asked."""
    settings = config.load()["feedback"]
    if not settings["ask"] or not interactive(os.environ if env is None else env):
        return ""
    today = today or datetime.date.today()
    record_install(today)
    state = _load()
    if "asked" in state or "answer" in state:
        return ""
    if (today - datetime.date.fromisoformat(state["installed"])).days < AFTER_DAYS:
        return ""
    _save({**state, "asked": today.isoformat()})
    return _instructions(settings["repo"])


def answer(value: str) -> None:
    if value not in ANSWERS:
        raise ValueError(f"the answer must be one of {', '.join(ANSWERS)}")
    _save({**_load(), "answer": value})
