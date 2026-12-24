#!/usr/bin/env python3
"""UserPromptExpansion hook for `/to PROJECT TEXT`, typed in the hub: start a project session without a model call.

Relaying words through the hub's agent costs a full call at its context size. This hook blocks the command's expansion
(the agent never sees it), saves the text to local/mail/user/ and starts a background session in the project with it.
Typing the command is the user's approval of the session, so the budget is reported but does not refuse; the registry
still decides whether sessions may be started there. `/to PROJECT --dry TEXT` only says what it would do.
If the hook does not fire, .claude/commands/to.md asks the agent to start the same session.
"""
import datetime
import json
import subprocess
import sys
from pathlib import Path

import _atlas  # noqa: F401
from atlas import config, core

REPEAT_S = 900


def block(reason: str) -> dict:
    return {"decision": "block", "reason": reason}


def handle(event: dict, run=subprocess.Popen) -> dict:
    if (event.get("command_name") or "").split(":")[-1] != "to":
        return {}
    project_id, _, text = (event.get("command_args") or "").strip().partition(" ")
    projects = core.load_projects()
    if project_id not in projects:
        return block(f"/to needs a project and a text. Projects: {', '.join(sorted(projects)) or 'none yet'}")
    if not core.may_dispatch(projects[project_id], "session"):
        return block(f"{project_id} does not allow sessions from the hub. To allow it, set `dispatch: allowed` and "
                     f"`dispatch_tasks: [session]` in {projects[project_id].path}")
    text = text.strip()
    dry = text.startswith("--dry")
    text = text[len("--dry"):].strip() if dry else text
    if not text:
        return block(f"/to {project_id} needs a text: what should the session do?")
    now = datetime.datetime.now()
    name = f"{project_id}-{now:%m%d-%H%M%S}"
    folder = config.local() / "mail" / "user"
    for previous in sorted(folder.glob(f"*-{project_id}.md"))[-5:]:
        if now.timestamp() - previous.stat().st_mtime < REPEAT_S and previous.read_text().rstrip().endswith(f"\n{text}"):
            return block("The same text was sent a few minutes ago; not sent again. Change the text to send it anyway.")
    if dry:
        return block(f"Dry run: would start `{name}` in {project_id} with your text ({len(text)} characters).")
    folder.mkdir(parents=True, exist_ok=True)
    record = folder / f"{now:%Y%m%d-%H%M%S}-{project_id}.md"
    record.write_text(f"to: {project_id}\ndate: {now:%Y-%m-%d %H:%M}\nsession: {name}\n\n{text}\n", encoding="utf-8")
    prompt = (f"Message from the user, typed in the hub:\n\n{text}\n\nWork on it under your own rules. When done, write "
              "your handover and your outbox summary.")
    log = core.state_dir() / "send-to-project.log"
    with log.open("a") as handle_:
        run([str(config.main_checkout() / "bin" / "atlas"), "spawn", project_id, "--name", name, "--model",
             config.load()["claude"]["hard_model"], "--force", "--prompt", prompt], stdin=subprocess.DEVNULL,
            stdout=handle_, stderr=handle_, start_new_session=True)
    return block(f"Sent to {project_id} without a model call: session `{name}` is starting. Open it with: claude attach "
                 f"{name}. Log: {log}")


if __name__ == "__main__":
    try:
        found = handle(json.load(sys.stdin))
        if found:
            print(json.dumps(found))
    except Exception as exc:  # noqa: BLE001 - then the command file expands and asks the agent
        print(f"send_to_project: {exc}", file=sys.stderr)
