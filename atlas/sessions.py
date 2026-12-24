"""Project sessions Atlas can see, start, stop and clear: Claude Code background sessions (`claude --bg`).

A session started here runs in the project's folder under the project's own CLAUDE.md, settings, sandbox and hooks
(unlike a subagent of the hub). `claude attach <name>` opens it.
"""
from __future__ import annotations

import datetime
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, core, staleness, transcripts, usage

CLEAR_HINT_K = 110
BLOCKED_HINT_MIN = 5
WAITING_LINES = 50
MAX_LISTED_MESSAGES = 12

SPAWN_FOOTER = """\
Atlas rules for this session (it runs unattended):
- If you run in a git worktree, commit on a branch and put the exact merge command in your summary. Write your outbox \
summary to the main checkout's .claude/hub/outbox/ if you can, else name its path.
- Anything a run, a decision or another session depends on goes to a git branch, the project's notes or the run folder \
before it is used, never only to a temporary folder. Code sent to a server is committed first and its commit id recorded.
- If you hand work to other sessions, name who decides when you are silent and after how long, and have them send a \
short status line at a fixed interval. Silence is never evidence that nothing failed.
- Nobody watches this session. Do not ask a question and wait for the answer here. Write the question to the outbox as \
a message with `type: question` (one question, the options, your recommendation), go on with everything that does not \
depend on it, or write your handover and finish.
- Use single simple commands (one tool per Bash call; `git add` with paths, never push), so no approval prompt stops you \
that nobody can answer. Write briefs for other agents the same way.
- What has to be checked later gets a timer you set yourself (CronCreate). List your timers under `## Timers` in the handover; \
if you start from a handover, compare them with CronList and set the missing ones again."""


class SessionError(RuntimeError):
    """A `claude` call failed."""


def _claude(*args: str, cwd: Optional[Path] = None, timeout: float = 600) -> subprocess.CompletedProcess:
    command = config.load()["claude"]["command"]
    try:
        return subprocess.run([command, *args], cwd=cwd, env=config.claude_env(), capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise SessionError(f"'{command}' not found; set it with: atlas setup --set claude.command=/path/to/claude") from None


def _checked(*args: str, cwd: Optional[Path] = None) -> str:
    result = _claude(*args, cwd=cwd)
    if result.returncode != 0:
        raise SessionError(f"claude {args[0]} failed: {(result.stderr or result.stdout).strip()[-400:]}")
    return result.stdout.strip()


def listing() -> List[Dict[str, Any]]:
    data = json.loads(_checked("agents", "--json") or "[]")
    return data if isinstance(data, list) else data.get("agents", data.get("sessions", []))


def project_of(cwd: str, projects: Dict[str, Path]) -> str:
    """The project with the longest matching path: a project inside another project's folder is its own."""
    hits = [(len(str(path)), pid) for pid, path in projects.items()
            if cwd == str(path) or cwd.startswith(str(path).rstrip("/") + "/")]
    return max(hits)[1] if hits else "-"


def transcript(session: Dict[str, Any]) -> Optional[Path]:
    sid = session.get("sessionId")
    if not sid:
        return None
    hits = sorted((config.claude_config_dir() / "projects").glob(f"*/{sid}.jsonl"), key=lambda f: f.stat().st_mtime)
    return hits[-1] if hits else None


def facts(session: Dict[str, Any]) -> Dict[str, Any]:
    """alive (has a process), ctx (thousand tokens of the last call), idle_min (since the transcript changed)."""
    path = transcript(session)
    out: Dict[str, Any] = {"alive": bool(session.get("pid")), "ctx": None, "idle_min": None, "mtime": None,
                           "transcript": path}
    if path:
        tokens = transcripts.last_context(path)
        out["ctx"] = tokens // 1000 if tokens else None
        out["mtime"] = path.stat().st_mtime
        out["idle_min"] = (time.time() - out["mtime"]) / 60
    return out


def waiting_log() -> Path:
    """hooks/waiting.py appends a line here when a session waits for input."""
    return config.cache() / "waiting.log"


def waiting_text() -> str:
    path = waiting_log()
    return "\n".join(path.read_text(encoding="utf-8").splitlines()[-WAITING_LINES:]) if path.exists() else ""


def fmt(session: Dict[str, Any], projects: Dict[str, Path]) -> str:
    found = facts(session)
    age_h = (time.time() * 1000 - session.get("startedAt", 0)) / 3.6e6
    state = session.get("status", "?") + (f"/{session['state']}" if session.get("state") else "")
    if not found["alive"]:
        state = "DEAD (stale row)"
    flags = ""
    if found["alive"] and (found["ctx"] or 0) >= CLEAR_HINT_K:
        flags += "  <- big: hand over + clear"
    if found["alive"] and "blocked" in state and (found["idle_min"] or 0) > BLOCKED_HINT_MIN:
        flags += "  <- waits for input"
    ctx = f"{found['ctx']}k" if found["ctx"] else "?"
    idle = f"{found['idle_min']:.0f} min" if found["idle_min"] is not None else "?"
    return (f"{project_of(session.get('cwd', ''), projects):<18} {session.get('name') or '?':<32} "
            f"{session.get('id') or '(interactive)':<14} {state:<17} {age_h:6.1f} h  ctx {ctx:>5}  idle {idle}{flags}")


def start(path: Path, name: str, prompt: str, model: Optional[str] = None) -> str:
    """model None = the folder's own setting."""
    return _checked("--bg", "--name", name, *(["--model", model] if model else []), prompt, cwd=path)


def stop(session_id: str) -> str:
    return _checked("stop", session_id)


def logs(session_id: str) -> str:
    return _checked("logs", session_id)


# ---------------------------------------------------------------- spawn

def _open_mail_footer(project_id: str, path: Path, mark: bool) -> str:
    """Tell every started session about the messages nobody has answered yet."""
    waiting = core.open_messages(project_id, path)
    if not waiting:
        return ""
    shown = waiting[-MAX_LISTED_MESSAGES:]
    if mark:
        delivered = core.state_dir() / "delivered.json"
        seen = json.loads(delivered.read_text()) if delivered.exists() else {}
        seen[project_id] = sorted(set(seen.get(project_id, [])) | {d.path.name for d, _ in shown})
        delivered.write_text(json.dumps(seen, indent=1))
    lines = [f"- .claude/hub/inbox/{d.path.name}: {d.get('title')}" + (" (deferred: later)" if answer else "")
             for d, answer in shown]
    if len(waiting) > len(shown):
        lines.append(f"(and {len(waiting) - len(shown)} older ones in .claude/hub/inbox/)")
    return ("\n\nOpen hub messages (read the ones that touch your task). A message stays open until your outbox has a "
            "line for it: `inbox <exact file name>: applied|declined|later - reason`:\n" + "\n".join(lines))


def spawn_prompt(project_id: str, path: Path, prompt: str, mark: bool) -> str:
    return prompt.rstrip() + "\n\n" + SPAWN_FOOTER + _open_mail_footer(project_id, path, mark)


def spawn(project_id: str, name: str, prompt: str, model: str = "", force: bool = False, dry_run: bool = False) -> int:
    """Start a background session in a project, if its registry entry and the budget allow it."""
    project = core.get_project(project_id)
    if not core.may_dispatch(project, "session"):
        print(f"refused: {project_id} has dispatch '{project.get('dispatch')}' with tasks "
              f"{project.get_list('dispatch_tasks')}. To allow it, set `dispatch: allowed` and "
              f"`dispatch_tasks: [session]` in {project.path}")
        return 1
    budget = usage.budget()
    print("budget: " + budget.verdict)
    if not usage.may_spend(budget) and not force:
        print("refused by the budget (--force only when the user says so)")
        return 2
    path = core.project_dir(project)
    model = model or config.load()["claude"]["spawn_model"]
    full = spawn_prompt(project_id, path, prompt, mark=not dry_run)
    print(f"model: {model or 'project setting'}")
    if dry_run:
        print(f"dry run: would start '{name}' in {path} with:\n\n{full}")
        return 0
    print(start(path, name, full, model=model or None))
    return 0


# ---------------------------------------------------------------- clear

def _write_handover(session: Dict[str, Any], handover: Path, is_hub: bool) -> str:
    """Resume the stopped session once in print mode, allowed only to read and to write its handover.

    A running background session accepts no prompt from outside; a stopped one can be resumed."""
    rel = os.path.relpath(handover, session["cwd"])
    prompt = (f"This session is being cleared. Write or update {rel} now so a fresh session can continue: state, what "
              "is done, what is open, the next step, the files and commands it needs. Rewrite it as the current state, "
              "do not append blocks. Do nothing else: no other edits, no commits.")
    if is_hub:
        prompt += (f" Format: at most {staleness.LIMIT_BYTES} bytes; sections '## State', '## Timers', '## Open'; each "
                   "Open line is '- item | check: how to see whether it is done | as of YYYY-MM-DD HH:MM'.")
    result = _claude("-p", prompt, "--resume", session["sessionId"], "--allowedTools",
                     f"Read,Grep,Glob,Edit({rel}),Write({rel})", cwd=Path(session["cwd"]))
    return (result.stdout or result.stderr).strip()[-400:]


def _is_stale(handover: Path, work: Optional[float]) -> bool:
    return not handover.exists() or (work is not None and handover.stat().st_mtime < work)


def _archive(handover: Path) -> None:
    folder = handover.parent / "handover-archive"
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{datetime.date.today()}.md").open("a", encoding="utf-8") as handle:
        handle.write("\n" + handover.read_text(encoding="utf-8"))


def handover_path(project_id: str, override: str = "") -> Optional[Path]:
    if override:
        return Path(override).expanduser().resolve()
    if project_id == core.HUB:
        return core.hub_handover()
    project = core.load_projects().get(project_id)
    return core.project_dir(project) / (project.get("handover") or "notes/HANDOVER.md") if project else None


def clear(wanted: str, handover_override: str = "", respawn: bool = True, dry_run: bool = False) -> int:
    """Clear an idle background session: stop, write the handover if it is older than the last work, start fresh.

    /clear exists only inside a session, so this is the way to clear one nobody attends. 2 = refused, 3 = failed."""
    projects = core.project_paths(with_hub=True)
    match = [s for s in listing() if wanted in (s.get("id"), s.get("name"), s.get("sessionId"))]
    if len(match) != 1:
        print(f"{len(match)} sessions match '{wanted}' (see `atlas sessions`)")
        return 1
    session, found = match[0], facts(match[0])
    pid = project_of(session.get("cwd", ""), projects)
    handover = handover_path(pid, handover_override)
    refuse = []
    if session.get("kind") != "background" or not session.get("id"):
        refuse.append("interactive session: only the user can /clear it")
    if not found["alive"]:
        refuse.append("no process (stale row): nothing to clear")
    if session.get("status") != "idle" or session.get("state") == "blocked":
        refuse.append(f"status '{session.get('status')}/{session.get('state') or '-'}': try again when it is idle")
    if handover is None:
        refuse.append(f"no handover location: the folder belongs to no registered project (use --handover)")
    elif pid != core.HUB and pid in projects and not core.may_dispatch(core.get_project(pid), "clear"):
        refuse.append(f"the registry entry of {pid} does not list `clear` in dispatch_tasks")
    if refuse:
        print("not cleared:\n- " + "\n- ".join(refuse))
        return 2
    assert handover is not None
    work = transcripts.last_work(found["transcript"]) if found["transcript"] else None
    stale = _is_stale(handover, work)
    model = transcripts.last_model(found["transcript"]) if found["transcript"] else None  # a cleared session keeps it
    print(f"{session['id']} {session.get('name')}: ctx {found['ctx'] or '?'}k, handover "
          f"{'older than the last work: will be written' if stale else 'current'}, fresh model {model or 'default'}")
    if dry_run:
        return 0
    print(stop(session["id"]))
    if stale:
        if handover.exists():
            _archive(handover)
        handover.parent.mkdir(parents=True, exist_ok=True)
        print("handover writer: " + _write_handover(session, handover, pid == core.HUB))
        if _is_stale(handover, work):
            print(f"FAILED: {handover} was not updated. The session stays stopped and nothing was started. "
                  f"Resume it by hand: claude --resume {session['sessionId']}")
            return 3
    if not respawn:
        print("stopped, no fresh session (--no-respawn)")
        return 0
    prompt = (f"Fresh session after Atlas cleared {session['id']} ({session.get('name')}). Read "
              f"{os.path.relpath(handover, session['cwd'])} and continue the open work it names, under your own rules.")
    if pid in projects and pid != core.HUB:
        prompt = spawn_prompt(pid, projects[pid], prompt, mark=True)
    print("fresh session: " + start(Path(session["cwd"]), session.get("name") or "cleared", prompt, model=model))
    return 0
