"""Weekly review input: what last week's transcripts say about the setup, per project. Costs no tokens.

signals -> (optional) draft by the second model -> a short hub session that verifies it (skill weekly-review).
The signals quote your prompts, so they stay in local/state/weekly/.
"""
from __future__ import annotations

import datetime
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

from . import config, core, second_model, sessions, transcripts, usage

PROMPT_CHARS, ERROR_CHARS, COMMAND_CHARS = 400, 240, 160
MAX_PROMPTS, MAX_ERRORS, REPEAT_MIN = 60, 40, 3
DRAFT_PROMPT = config.CHECKOUT / ".claude" / "skills" / "weekly-review" / "draft-prompt.md"


def folder() -> Path:
    path = core.state_dir() / "weekly"
    path.mkdir(parents=True, exist_ok=True)
    return path


def last_run() -> str:
    """Date of the last review: a run of the job, or a report written by hand."""
    dates = [p.name[:10] for p in folder().glob("*-signals.md")]
    dates += [p.stem for p in (core.reports_dir() / "weekly").glob("????-??-??.md")]
    return max(dates, default="")


def _enabled_path() -> Path:
    return folder() / "enabled"


def record_enabled(on: bool) -> None:
    """Keeps the first date while the module stays on, so that a review is not called late before one was due."""
    if not on:
        _enabled_path().unlink(missing_ok=True)
    elif not _enabled_path().exists():
        _enabled_path().write_text(datetime.date.today().isoformat(), encoding="utf-8")


def overdue(max_days: int) -> str:
    """What to tell the user, or '' while the last review, or turning the module on, is recent enough."""
    last = last_run()
    since = last or (_enabled_path().read_text(encoding="utf-8").strip() if _enabled_path().exists() else "")
    if since and (datetime.date.today() - datetime.date.fromisoformat(since)).days <= max_days:
        return ""
    return f"the weekly review last ran {last}" if last else f"the weekly review has not run since it was turned on ({since or '?'})"


def _content(record: Dict[str, Any]) -> Any:
    message = record.get("message")
    return message.get("content") if isinstance(message, dict) else None


def _prompt(record: Dict[str, Any]) -> str:
    """A prompt the user typed, '' for tool results, hook text and command output."""
    content = _content(record)
    if record.get("type") != "user" or record.get("isMeta") or not isinstance(content, str):
        return ""
    text = " ".join(content.split())
    return "" if text.startswith("<") else text


def _errors(record: Dict[str, Any]) -> List[str]:
    content, out = _content(record), []
    for block in content if record.get("type") == "user" and isinstance(content, list) else []:
        if isinstance(block, dict) and block.get("is_error"):
            body = block.get("content")
            out.append(" ".join((body if isinstance(body, str) else json.dumps(body)).split())[:ERROR_CHARS])
    return out


def _commands(record: Dict[str, Any]) -> List[str]:
    content = _content(record)
    return [" ".join(str((b.get("input") or {}).get("command", "")).split())[:COMMAND_CHARS]
            for b in (content if record.get("type") == "assistant" and isinstance(content, list) else [])
            if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Bash"]


def project_signals(path: Path, since: float) -> str:
    """'' when the project had no session in the window."""
    base = config.claude_config_dir() / "projects" / usage.encode(path)
    prompts, errors, commands, count = [], [], Counter(), 0
    for main in sorted(base.glob("*.jsonl")):
        if main.stat().st_mtime < since:
            continue
        count += 1
        for file in [main, *sorted((base / main.stem / "subagents").glob("*.jsonl"))]:
            for record in transcripts.records(file):
                if transcripts.epoch(record.get("timestamp") or "") < since:
                    continue
                where = f"[{main.stem[:8]}{'' if file == main else ' subagent'} {record['timestamp'][:16]}]"
                if file == main and _prompt(record):
                    prompts.append(f"- {where} {_prompt(record)[:PROMPT_CHARS]}")
                errors += [f"- {where} {e}" for e in _errors(record)]
                commands.update(c for c in _commands(record) if c)
    if not count:
        return ""
    repeats = [f"- {n}x `{c}`" for c, n in commands.most_common(15) if n >= REPEAT_MIN]
    return "\n".join([f"active sessions: {count}", "", f"### Prompts ({len(prompts)}, last {MAX_PROMPTS})",
                      *prompts[-MAX_PROMPTS:], "", f"### Tool errors ({len(errors)}, last {MAX_ERRORS})",
                      *errors[-MAX_ERRORS:], "", f"### Bash commands run {REPEAT_MIN}+ times", *repeats])


def write_signals(days: float = 7.0) -> Path:
    since = time.time() - days * usage.DAY
    excluded = set(config.load()["weekly_review"]["exclude_projects"])
    projects = {pid: p for pid, p in core.project_paths(with_hub=True).items() if pid not in excluded}
    parts = [f"# Weekly signals, last {days:g} days ({time.strftime('%Y-%m-%d %H:%M')})", "",
             "budget: " + usage.budget().verdict, "", usage.render(usage.build(projects, since), top=12)]
    for pid, path in sorted(projects.items()):
        body = project_signals(path, since)
        if body:
            parts += [f"## Project {pid}", body, ""]
    out = folder() / f"{datetime.date.today()}-signals.md"
    out.write_text("\n".join(parts) + "\n", encoding="utf-8")
    return out


def run() -> int:
    config.require("weekly_review")
    day = datetime.date.today().isoformat()
    signals = write_signals()
    print(f"signals: {signals}")
    draft = folder() / f"{day}-draft.md"
    if config.enabled("second_model"):
        try:
            print("draft: " + second_model.ask(draft, DRAFT_PROMPT, [signals]))
        except (ValueError, RuntimeError, OSError) as exc:
            print(f"no draft from the second model ({exc}); the session works from the signals alone")
    if not config.load()["weekly_review"]["start_session"]:
        return 0
    found = usage.budget()
    if not usage.may_spend(found):
        print(f"no session: {found.verdict}. The files wait for the next hub session.")
        return 0
    prompt = f"Weekly review {day}: follow the skill weekly-review. Signals: {signals}."
    if draft.exists():
        prompt += f" Draft by the second model: {draft}."
    print(sessions.start(config.main_checkout(), f"atlas-weekly-{day}", prompt))
    return 0
