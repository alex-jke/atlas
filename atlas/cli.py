"""atlas: one harness for all your Claude Code projects. `atlas COMMAND --help` explains a command."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import List

from . import __version__, config, core, docs


def _setup(a: argparse.Namespace) -> int:
    from . import detect, setup
    if a.questions:
        found = detect.machine()
        settings = setup.base_settings(found)
        rows = [{**q, "current": setup.shown(settings, q["key"])} for q in setup.questions(found)]
        print(json.dumps({"detected": found, "configured": config.exists(), "questions": rows}, indent=1))
        return 0
    return setup.run(a.set, a.yes)


def _config(_: argparse.Namespace) -> int:
    print("\n".join(config.summary(config.load())))
    print(f"file: {config.config_path()}" + ("" if config.exists() else " (missing: run `atlas setup`)"))
    return 0


def _detect(a: argparse.Namespace) -> int:
    from . import detect
    print(json.dumps(detect.project(Path(a.path), online=not a.offline) if a.path else detect.machine(), indent=1))
    return 0


def _inventory(a: argparse.Namespace) -> int:
    from . import detect
    print(detect.inventory_entry(a.entry, config.owner()) if a.entry else detect.inventory())
    return 0


def _projects(_: argparse.Namespace) -> int:
    from . import detect
    known = {path.resolve(): pid for pid, path in core.project_paths().items()}
    for path in detect.find_projects(config.code_root()):
        print(f"{known.get(path.resolve(), '-'):<24} {path}")
    print(f"\n'-' = not connected yet: atlas onboard PATH   (searched {config.code_root()})")
    return 0


def _onboard(a: argparse.Namespace) -> int:
    from . import guard, onboard
    plan = onboard.make_plan(Path(a.path), a.template, a.tier, a.id, a.accepts, a.tracked, a.sandbox, a.mission,
                             online=not a.offline, test=a.test, lint=a.lint)
    print(onboard.describe(plan))
    if not a.apply:
        print("\nPreview only, nothing was written. Add --apply to do it.")
        return 0
    entry = onboard.apply(plan, a.dispatch or "ask")
    if a.dispatch and docs.read(entry).get("dispatch") != a.dispatch:
        print(f"\nNOT changed: the project was registered before with dispatch '{docs.read(entry).get('dispatch')}'. To change it, "
              f"edit {entry}")
    guard.refresh_hub()
    gaps = onboard.todos(plan)
    print(f"\nDone. Registry entry: {entry}")
    if gaps:
        print("Fill these gaps (they are the project's files, so do it there, not from the hub):\n  " + "\n  ".join(gaps))
    print("Next: start a new Claude session in the project and accept its trust prompt.")
    return 0


def _disconnect(a: argparse.Namespace) -> int:
    from . import guard, onboard
    print("\n".join(onboard.disconnect(a.project, a.apply)))
    if a.apply:
        guard.refresh_hub()
    print("\nDone." if a.apply else "\nPreview only, nothing was changed. Add --apply to do it.")
    return 0


def _check(_: argparse.Namespace) -> int:
    count, errors = core.check()
    print("\n".join([*errors, f"{count} entries and projects checked, {len(errors)} problem(s)"]))
    return 1 if errors else 0


def _index(_: argparse.Namespace) -> int:
    print(f"indexed {core.build_index()} entries")
    return 0


def _find(a: argparse.Namespace) -> int:
    rows = core.find(" ".join(a.query), a.kind, a.scope, reader=_public_caller())
    for r in rows:
        print(f"{r['id']:<44} {r['kind']:<10} {r['scope']:<8} {r['title']}")
    print("" if rows else "no match")
    return 0


def _show(a: argparse.Namespace) -> int:
    for doc in core.readable(_public_caller()):
        if doc.get("id") == a.id:
            print(doc.path.read_text(encoding="utf-8"))
            return 0
    print(f"no entry '{a.id}' (try: atlas find {a.id})", file=sys.stderr)
    return 1


def _collect(_: argparse.Namespace) -> int:
    copied = core.collect()
    for path in copied:
        try:
            problems = docs.validate_message(docs.read(path))
        except docs.FormatError as exc:
            problems = [str(exc)]
        print(f"new: {path}" + (f"  ({'; '.join(problems)})" if problems else ""))
    print(f"{len(copied)} new message(s)")
    return 0


def _send(a: argparse.Namespace) -> int:
    print(f"sent: {core.send(a.project, Path(a.message))}")
    return 0


def _inbox(a: argparse.Namespace) -> int:
    messages = core.unread(Path(a.path))
    for doc in messages:
        print(f"- [{doc.get('type')}] {doc.get('title')} ({doc.path.name})")
    print("" if messages else "inbox empty")
    return 0


def _drift(_: argparse.Namespace) -> int:
    print(core.drift(), end="")
    return 0


def _status(_: argparse.Namespace) -> int:
    kinds: dict = {}
    for entry in core.load_entries():
        kinds[entry.get("kind")] = kinds.get(entry.get("kind"), 0) + 1
    print("kb: " + ", ".join(f"{n} {kind}" for kind, n in sorted(kinds.items())))
    for pid, project in sorted(core.load_projects().items()):
        path = core.project_dir(project)
        print(f"  {pid:<24} tier {project.get('tier')}  {project.get('status'):<7} dispatch={project.get('dispatch'):<7} "
              f"open messages={len(core.open_messages(pid, path))} "
              f"outbox={len(core.markdown_files(path / core.MAIL_FOLDER / 'outbox'))}")
    if not core.load_projects():
        print("  no projects yet: atlas projects, then atlas onboard PATH")
    print(f"mail waiting for curation: {len(core.markdown_files(core.incoming_dir()))}")
    # A background session can work in a git worktree and commit to a side branch; list those so nothing gets lost.
    result = subprocess.run(["git", "-C", str(config.main_checkout()), "branch", "--no-merged", "HEAD",
                             "--format=%(refname:short)"], capture_output=True, text=True)
    if result.stdout.split():
        print(f"unmerged Atlas branches: {', '.join(result.stdout.split())}")
    return 0


def _acting(named: str, option: str) -> str:
    """The project a command acts for: the one it is called in. The hub, and a terminal outside all projects, may name any."""
    caller = core.project_at(Path.cwd())
    if caller in ("", core.HUB):
        return named
    if caller == core.UNKNOWN:
        raise ValueError("this repository is not connected to Atlas, so it can act for no project; call this from the hub")
    if named and named != caller:
        raise ValueError(f"this is the project {caller}, so {option} cannot be {named}")
    return caller


def _public_caller() -> str:
    """The project this is called in, if it accepts only public text; else ''. A repository Atlas does not know counts as public."""
    from . import notices
    caller = core.project_at(Path.cwd())
    if caller == core.UNKNOWN:
        print("this repository is not connected to Atlas: only public text is shown", file=sys.stderr)
    return caller if caller and notices.public_only(caller) else ""


def _claims_for_caller(claims: List[dict]) -> List[dict]:
    """What another project does on a server is private text; a project that accepts only public text does not get it."""
    caller = _public_caller()
    if not caller:
        return claims
    return [c if c["project"] == caller else {**c, "purpose": ""} for c in claims]


def _board(a: argparse.Namespace) -> int:
    from . import board
    config.require("board")
    a.project = _acting(a.project, "--project") if a.action != "list" else ""
    if a.action == "list":
        claims = _claims_for_caller(board.active())
        print("\n".join(map(board.fmt, claims)) if claims else "no active claims")
        return 0
    if not a.server or not a.project:
        raise ValueError(f"{a.action} needs SERVER and --project")
    core.get_project(a.project)
    servers = config.load()["board"]["servers"]
    if servers and a.server not in servers:
        raise ValueError(f"unknown server '{a.server}' (known: {', '.join(servers)}; set board.servers)")
    if a.action == "release":
        print(f"released {board.release(a.server, a.project)} claim(s)")
        return 0
    until = board.parse_until(a.until, a.hours, time.time())
    clashes = board.claim(a.server, a.project, a.gpus, until, a.purpose, force=a.force)
    if clashes:
        print("CLASH, not recorded (--force only after agreeing with the other project):", file=sys.stderr)
        print("\n".join("  " + board.fmt(c) for c in _claims_for_caller(clashes)), file=sys.stderr)
        return 2
    print("claimed: " + board.fmt({"server": a.server, "project": a.project, "gpus": a.gpus, "until": until,
                                   "purpose": a.purpose}))
    return 0


def _notice(a: argparse.Namespace) -> int:
    from . import notices
    acting = _acting(a.sender, "--from") if a.action == "post" else _acting(a.project, "--project")
    known = set(core.load_projects()) | {core.HUB}
    if a.action == "post":
        a.sender = acting
        if a.sender not in known or a.to not in known | {"all"}:
            names = "a connected project" if _public_caller() else f"one of {', '.join(sorted(known))}"
            raise ValueError(f"--from must be {names}; --to too, or 'all'")
        print("posted: " + notices.fmt(notices.post(a.sender, a.to, a.text, scope=a.scope)))
        return 0
    a.project = acting
    if a.project not in known:
        raise ValueError(f"read needs --project, one of {', '.join(sorted(known))}")
    print("\n".join(map(notices.fmt, notices.read(a.project, mark=not a.peek))) or "no new notices")
    return 0


def _sessions(_: argparse.Namespace) -> int:
    from . import sessions
    projects = core.project_paths(with_hub=True)
    lines = [sessions.fmt(s, projects) for s in sessions.listing()]
    print("\n".join(lines) or "no sessions")
    return 0


def _spawn(a: argparse.Namespace) -> int:
    from . import sessions
    prompt = Path(a.prompt_file).read_text(encoding="utf-8") if a.prompt_file else a.prompt
    if not prompt.strip():
        raise ValueError("give --prompt or --prompt-file")
    return sessions.spawn(a.project, a.name, prompt, a.model, a.force, a.dry_run)


def _stop(a: argparse.Namespace) -> int:
    from . import sessions
    print(sessions.stop(a.id))
    return 0


def _logs(a: argparse.Namespace) -> int:
    from . import sessions
    print(sessions.logs(a.id))
    return 0


def _clear(a: argparse.Namespace) -> int:
    from . import sessions
    return sessions.clear(a.id, a.handover, respawn=not a.no_respawn, dry_run=a.dry_run)


def _budget(a: argparse.Namespace) -> int:
    from . import usage
    found = usage.budget()
    print("\n".join([*(() if a.short else found.lines), found.verdict]))
    return 0


def _usage(a: argparse.Namespace) -> int:
    from . import usage
    reader = _public_caller()
    report = usage.build(core.project_paths(with_hub=True), time.time() - a.days * usage.DAY)
    if reader:
        report = report.only(reader)
        a.write = False  # the hub's report is about all projects
    text = usage.render(report, top=a.top)
    print(f"budget: {usage.budget().verdict}\n\n{text}", end="")
    if a.write:
        core.reports_dir().mkdir(parents=True, exist_ok=True)
        (core.reports_dir() / "usage.md").write_text(text, encoding="utf-8")
    return 0


def _ask(a: argparse.Namespace) -> int:
    from . import second_model
    print(second_model.ask(Path(a.out), Path(a.prompt), [Path(f) for f in a.files]))
    return 0


def _notify(a: argparse.Namespace) -> int:
    from . import notify
    ok, why = notify.push(a.title, a.message)
    print(why)
    return 0 if ok else 1


def _watchdog(a: argparse.Namespace) -> int:
    from . import watchdog
    config.require("watchdog")
    try:
        return watchdog.run(a.dry_run)
    except Exception as exc:
        if not a.dry_run:  # the scheduler shows nobody the exit code
            watchdog.log(f"ERROR {type(exc).__name__}: {exc}")
        raise


def _weekly(a: argparse.Namespace) -> int:
    from . import weekly
    if a.action == "signals":
        print(weekly.write_signals(a.days))
        return 0
    return weekly.run()


def _remote_control(_: argparse.Namespace) -> int:
    config.require("remote_control")
    command = config.load()["claude"]["command"]
    os.chdir(config.main_checkout())
    os.execvpe(command, [command, "remote-control", "--name", "atlas-hub", "--spawn", "same-dir"], config.claude_env())


def _schedule(a: argparse.Namespace) -> int:
    from . import schedule
    if a.action == "show":
        found = schedule.plan(a.job)
        for path, content in found.files.items():
            print(f"# {path}\n{content.decode()}")
        print("\n".join([*([found.cron_line] if found.cron_line else []), *(f"note: {n}" for n in found.notes),
                         *("activate: " + " ".join(c) for c in found.activate)]))
    else:
        {"activate": schedule.activate, "remove": schedule.remove}[a.action](a.job)
    return 0


def _updates(a: argparse.Namespace) -> int:
    from . import updates
    config.require("updates")
    if a.action == "queue":
        if not a.target or not a.title:
            raise ValueError("queue needs FILE and --title")
        item = updates.queue(Path(a.target), a.title, a.checked)
        print(f"queued {item['id']}; review window ends {time.strftime('%a %H:%M', time.localtime(item['send_after']))}")
    elif a.action == "list":
        print("\n".join(f"{i['id']}  {i['status']:<10} {i['title']}" for i in updates.items()) or "no updates")
    else:
        print(f"{a.target}: {updates.decide(a.target, approve=a.action == 'approve')}")
    return 0


def _page(a: argparse.Namespace) -> int:
    from . import page
    size = page.build(Path(a.out), a.title, a.tabs, notes=a.notes)
    print(f"{a.out} ({size // 1024} KiB)")
    return 0


def _overview(a: argparse.Namespace) -> int:
    from . import overview
    if a.out:
        config.require("overview")
        Path(a.out).write_text(overview.page(), encoding="utf-8")
        print(a.out)
    else:
        overview.serve(a.port)
    return 0


def _ticket(a: argparse.Namespace) -> int:
    from . import tickets
    if a.action == "list":
        rows = [t for t in tickets.load() if a.all or t.get("status") not in tickets.CLOSED]
        print("\n".join(f"{t.get('id')}  {t.get('status'):<12} {t.get('priority'):<3} {t.get('owner'):<14} {t.get('title')}"
                        for t in rows) or "no tickets")
    elif a.action == "new":
        print(tickets.new(a.target, a.owner, a.priority, a.note))
    else:
        print(tickets.set_status(a.target, a.status, a.note))
    return 0


def _feedback(a: argparse.Namespace) -> int:
    from . import feedback
    feedback.answer(a.answer)
    print("noted, thank you; Atlas will not ask again")
    return 0


def _away(a: argparse.Namespace) -> int:
    from . import away
    if a.action in ("install", "uninstall"):
        if a.action == "install":
            config.require("away")
        print("\n".join(away.set_hooks(a.action == "install", a.apply)))
        if not a.apply:
            print("Preview only, nothing was changed. Add --apply to do it.")
        return 0
    if a.action == "on":
        away.start(a.hours)
    elif a.action == "off":
        away.stop()
    print("\n".join(away.status()))
    return 0


def _scan(a: argparse.Namespace) -> int:
    tool = config.CHECKOUT / "templates" / "base" / ".claude" / "tools" / "scan_private.py"
    command = [sys.executable, "-I", str(tool), a.path, *(["--history"] if a.history else [])]
    return subprocess.run([*command, *(["--terms", a.terms] if a.terms else [])]).returncode


def parser() -> argparse.ArgumentParser:
    # no abbreviations: permission rules look for the full option, for example --force
    top = argparse.ArgumentParser(prog="atlas", description=__doc__, allow_abbrev=False)
    top.add_argument("--version", action="version", version=__version__)
    sub = top.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add(name: str, func, text: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=text, description=text, allow_abbrev=False)
        p.set_defaults(func=func)
        return p

    p = add("setup", _setup, "first run and later changes: detect, ask for the rest, write local/config.json")
    p.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="answer without asking (repeatable)")
    p.add_argument("--yes", action="store_true", help="accept what was detected, ask nothing")
    p.add_argument("--questions", action="store_true", help="print detection and questions as JSON (used by the skill)")
    add("config", _config, "show the configuration")
    p = add("detect", _detect, "what this machine, or the project at PATH, looks like (JSON)")
    p.add_argument("path", nargs="?", default="")
    p.add_argument("--offline", action="store_true", help="do not ask the git host whether the repository is public")
    p = add("inventory", _inventory, "facts about this machine for a kb entry")
    p.add_argument("--entry", default="", metavar="NAME", help="print the whole kb entry machine.NAME, header included")
    add("projects", _projects, "git repositories in the projects folder, and which are connected")
    p = add("onboard", _onboard, "connect a project; a preview unless --apply is given")
    p.add_argument("path")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--template", default="base", help="base (default) or research")
    p.add_argument("--tier", default="", choices=["", "S", "M", "L"], help="how much harness (default: from the size)")
    p.add_argument("--id", default="")
    p.add_argument("--accepts", default="", choices=["", "public", "private"], help="which messages may reach it")
    p.add_argument("--dispatch", default="", choices=["", *sorted(docs.DISPATCH_LEVELS)],
                   help="may the hub start sessions there? (default: ask)")
    p.add_argument("--tracked", action="store_true", help="the harness files are meant to be committed")
    p.add_argument("--sandbox", action="store_true", help="also turn on Claude Code's Bash sandbox")
    p.add_argument("--mission", default="", help="one sentence for the CLAUDE.md")
    p.add_argument("--test", default="", help="the test command, if the detected one is missing or wrong")
    p.add_argument("--lint", default="", help="the lint command, likewise")
    p.add_argument("--offline", action="store_true")

    p = add("disconnect", _disconnect, "undo an onboarding; a preview unless --apply is given. Files you changed stay")
    p.add_argument("project")
    p.add_argument("--apply", action="store_true")

    add("check", _check, "validate kb, registry, mail and handover")
    add("index", _index, "rebuild the search index")
    p = add("find", _find, "search the knowledge base")
    p.add_argument("query", nargs="+")
    p.add_argument("--kind", default="", choices=["", "project", *sorted(docs.KINDS)])
    p.add_argument("--scope", default="", choices=["", *sorted(docs.SCOPES)])
    p = add("show", _show, "print one kb entry")
    p.add_argument("id")
    add("collect", _collect, "copy new outbox messages of all projects into local/mail/incoming")
    p = add("send", _send, "put a message file into a project's inbox")
    p.add_argument("project")
    p.add_argument("message")
    p = add("inbox", _inbox, "messages in a project folder's inbox")
    p.add_argument("path", nargs="?", default=".")
    add("drift", _drift, "which project follows which practice, and stale copied facts")
    add("status", _status, "registry, mail and kb at a glance")
    p = add("ticket", _ticket, "list | new TITLE | set ID --status S")
    p.add_argument("action", choices=["list", "new", "set"])
    p.add_argument("target", nargs="?", default="")
    p.add_argument("--status", default="done")
    p.add_argument("--owner", default="hub")
    p.add_argument("--priority", default="P2")
    p.add_argument("--note", default="", help="new: the description; set: the evidence")
    p.add_argument("--all", action="store_true")

    add("sessions", _sessions, "running Claude sessions by project")
    p = add("spawn", _spawn, "start a background session in a project (registry and budget decide)")
    p.add_argument("project")
    p.add_argument("--name", required=True)
    p.add_argument("--prompt", default="")
    p.add_argument("--prompt-file", default="")
    p.add_argument("--model", default="")
    p.add_argument("--force", action="store_true", help="ignore the budget; only when the user says so")
    p.add_argument("--dry-run", action="store_true")
    p = add("stop", _stop, "stop a background session")
    p.add_argument("id")
    p = add("logs", _logs, "recent output of a background session")
    p.add_argument("id")
    p = add("clear", _clear, "handover, stop, fresh session")
    p.add_argument("id", help="id or name from `atlas sessions`")
    p.add_argument("--handover", default="", help="handover file (default: notes/HANDOVER.md)")
    p.add_argument("--no-respawn", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p = add("budget", _budget, "does the week last until its reset?")
    p.add_argument("--short", action="store_true")
    p = add("usage", _usage, "tokens by project, agent, model, and what fills the context")
    p.add_argument("--days", type=float, default=7.0)
    p.add_argument("--top", type=int, default=15)
    p.add_argument("--write", action="store_true", help="also write local/reports/usage.md")

    p = add("board", _board, "shared servers: list | claim SERVER | release SERVER")
    p.add_argument("action", choices=["list", "claim", "release"])
    p.add_argument("server", nargs="?", default="")
    p.add_argument("--project", default="")
    p.add_argument("--gpus", default="all", help="'all' or comma-separated indices")
    p.add_argument("--hours", type=float, default=12.0)
    p.add_argument("--until", default="", help="local time YYYY-MM-DDTHH:MM (instead of --hours)")
    p.add_argument("--purpose", default="")
    p.add_argument("--force", action="store_true")
    p = add("notice", _notice, "facts between projects: post --to B|all --text T [--scope public] | read. Sender and reader are the "
            "project you are in; from the hub, name them with --from and --project")
    p.add_argument("action", choices=["post", "read"])
    p.add_argument("--from", dest="sender", default="")
    p.add_argument("--scope", default="private", choices=sorted(docs.SCOPES),
                   help="private (default) does not reach projects that accept only public text")
    p.add_argument("--to", default="all")
    p.add_argument("--text", default="")
    p.add_argument("--project", default="")
    p.add_argument("--peek", action="store_true", help="read without marking as seen")
    p = add("ask", _ask, "one job for the second model: OUT PROMPT [FILE ...]; all three are files")
    p.add_argument("out", help="file the answer is written to")
    p.add_argument("prompt", help="file with the instructions, not the text itself")
    p.add_argument("files", nargs="*")
    p = add("notify", _notify, "send yourself a notification")
    p.add_argument("title")
    p.add_argument("message")
    p = add("watchdog", _watchdog, "one watchdog pass (the scheduler runs it)")
    p.add_argument("--dry-run", action="store_true")
    p = add("weekly", _weekly, "weekly review: signals (extract only) | run")
    p.add_argument("action", choices=["signals", "run"])
    p.add_argument("--days", type=float, default=7.0)
    add("remote-control", _remote_control, "keep a Remote Control entry point into the hub open")
    p = add("schedule", _schedule, "recurring jobs: show | activate | remove JOB")
    p.add_argument("action", choices=["show", "activate", "remove"])
    p.add_argument("job", choices=["watchdog", "weekly-review", "remote-control"])
    p = add("updates", _updates, "outgoing updates: queue FILE | list | approve ID | hold ID")
    p.add_argument("action", choices=["queue", "list", "approve", "hold"])
    p.add_argument("target", nargs="?", default="")
    p.add_argument("--title", default="")
    p.add_argument("--checked", default="", help="needed for queue: who checked the content, against what")
    p = add("page", _page, "Markdown files to one tabbed HTML page (needs pandoc)")
    p.add_argument("out")
    p.add_argument("title")
    p.add_argument("tabs", nargs="+", metavar="ID:LABEL:FILE.md[:CHECK.md]")
    p.add_argument("--notes", action="store_true", help="note boxes per section (for pages published as artifacts)")
    p = add("overview", _overview, "local overview page")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--out", default="", help="write the page to a file instead of serving it")
    p = add("feedback", _feedback, "record the answer to 'Do you like Atlas?' (stays on this machine)")
    p.add_argument("answer", choices=["yes", "no"])
    p = add("away", _away, "refuse prompts and questions while you are away: on [HOURS] | off | status | install | uninstall")
    p.add_argument("action", choices=["on", "off", "status", "install", "uninstall"])
    p.add_argument("hours", nargs="?", type=float, default=4.0, help="for on: how long (default 4, at most 120)")
    p.add_argument("--apply", action="store_true", help="for install and uninstall: do it, not only a preview")
    p = add("scan", _scan, "look for private strings in a repository before it is pushed")
    p.add_argument("path", nargs="?", default=".")
    p.add_argument("--history", action="store_true", help="every version in git, not only the files now")
    p.add_argument("--terms", default="", help="file with your own terms, one regex per line")
    return top


def main(argv: List[str]) -> int:
    args = parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"atlas {args.command}: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
