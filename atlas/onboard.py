"""Connect a project: detect its facts, show a plan, and (only with --apply) add the harness files.

Existing files are never overwritten. Hooks that contain this machine's paths go to .claude/settings.local.json, which
stays out of git. After onboarding, Atlas writes nothing in the project but messages in its inbox.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Tuple

from . import config, core, detect, docs, guard

TEMPLATES = config.CHECKOUT / "templates"
SNIPPET_BEGIN, SNIPPET_END = "<!-- atlas:begin -->", "<!-- atlas:end -->"
ALWAYS_EXCLUDED = [".claude/hub/", ".claude/atlas-path", ".claude/settings.local.json", ".claude/settings.local.json.bak",
                   ".claude/worktrees/", ".claude/preferences/", "notes/"]
TEXT_SUFFIXES = {".md", ".json", ".sh", ".py", ".html", ".txt"}


@dataclass
class Plan:
    facts: Dict[str, Any]
    template: str
    tracked: bool
    write: List[Tuple[Path, str, bool]] = field(default_factory=list)  # target, content, executable
    kept: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    new_claude_md: bool = False
    added: Dict[str, Any] = field(default_factory=dict)  # what Atlas put into settings.local.json: deny rules, sandbox


def template_names() -> List[str]:
    return sorted(p.parent.name for p in TEMPLATES.glob("*/manifest.json"))


def _chain(name: str) -> List[Tuple[Path, Dict[str, Any]]]:
    """The template and the ones it extends, base first."""
    folder = TEMPLATES / name
    if not (folder / "manifest.json").is_file():
        raise config.ConfigError(f"unknown template '{name}' (one of {', '.join(template_names())})")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    return (_chain(manifest["extends"]) if manifest.get("extends") else []) + [(folder, manifest)]


def _fill(text: str, facts: Dict[str, Any]) -> str:
    values = {
        "NAME": Path(facts["path"]).name, "ID": facts["id"], "DEFAULT_BRANCH": facts["default_branch"] or "main",
        "TEST_COMMAND": facts["test"] or "TODO: no test command found", "LINT_COMMAND": facts["lint"] or "none found",
        "LANGUAGES": ", ".join(facts["languages"]) or "unknown", "CI": facts["ci"] or "none found",
        "VISIBILITY": facts["visibility"], "TODAY": datetime.date.today().isoformat(),
        "MISSION": facts.get("mission") or "TODO: one or two sentences: what this project is for, and for whom.",
    }
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def _merge_hooks(settings: Dict[str, Any], hooks: Dict[str, Any], elsewhere: str = "") -> None:
    """Add hook groups whose commands are neither there yet nor in `elsewhere` (the text of another settings file)."""
    present = json.dumps(settings.get("hooks", {})) + elsewhere
    for event, groups in hooks.items():
        for group in groups:
            if not all(json.dumps(h["command"])[1:-1] in present for h in group["hooks"]):
                settings.setdefault("hooks", {}).setdefault(event, []).append(group)


def _merge_settings(settings: Dict[str, Any], extra: Dict[str, Any]) -> None:
    _merge_hooks(settings, extra.get("hooks", {}))
    for level, rules in extra.get("permissions", {}).items():
        present = settings.setdefault("permissions", {}).setdefault(level, [])
        present += [rule for rule in rules if rule not in present]


def _command(script: str, *args: str) -> str:
    """Silent when Atlas was moved or deleted: a failing UserPromptSubmit hook would block every prompt."""
    path = str(config.main_checkout() / "hooks" / script)
    return f'if [ -f "{path}" ]; then ' + " ".join(f'"{p}"' for p in (sys.executable, path, *args)) + "; fi"


def hook_group(script: str, *args: str) -> Dict[str, Any]:
    return {"hooks": [{"type": "command", "command": _command(script, *args)}]}


def local_settings(project_id: str) -> Dict[str, Any]:
    return {
        "hooks": {
            "SessionStart": [hook_group("inbox.py", project_id)],
            "UserPromptSubmit": [hook_group("context_nudge.py"), hook_group("notices.py", project_id)],
            "Notification": [hook_group("waiting.py")],
        },
        "statusLine": {"type": "command", "command": _command("statusline.py", project_id), "refreshInterval": 60},
    }


def _block(text: str) -> str:
    return f"{SNIPPET_BEGIN}\n{text}\n{SNIPPET_END}\n"


def _sandbox(neighbours: List[Path]) -> Dict[str, Any]:
    sandbox = json.loads((TEMPLATES / "base" / "sandbox.json").read_text(encoding="utf-8"))
    sandbox["filesystem"]["denyRead"] += [str(f) for f in neighbours]
    return sandbox


def _claude_md(root: Path, facts: Dict[str, Any], tracked: bool, chain: List[Tuple[Path, Dict[str, Any]]]) -> Tuple[Path, str, str]:
    """(target, content, note). A new file, or the marked block appended to the existing one."""
    extra = "".join((folder / m["claude_md_extra"]).read_text(encoding="utf-8") for folder, m in chain
                    if m.get("claude_md_extra"))
    existing = [p for p in (root / "CLAUDE.md", root / ".claude" / "CLAUDE.md") if p.is_file()]
    if any(SNIPPET_BEGIN in p.read_text(encoding="utf-8", errors="replace") for p in existing):
        return root / "CLAUDE.md", "", "the CLAUDE.md already has the Atlas block"
    target = root / "CLAUDE.md" if tracked else root / ".claude" / "CLAUDE.md"
    # an import is relative to the file it stands in
    snippet = _fill((TEMPLATES / "base" / "claude-md-snippet.md").read_text(encoding="utf-8"), facts).replace(
        "{{PREFERENCES}}", (".claude/" if tracked else "") + "preferences/INDEX.md").strip()
    if existing:
        # all of it inside the marks, so that `atlas disconnect` takes all of it out again
        inner = snippet + ("\n\n" + _fill(extra, facts).strip() if extra else "")
        note = ("your own text in CLAUDE.md stays, the Atlas block is added at its end" if target.is_file() else
                f"your CLAUDE.md is not changed, the Atlas block goes into a new {target.relative_to(root)}")
        note += "; the full working rules to compare with: templates/base/CLAUDE.md"
        before = target.read_text(encoding="utf-8").rstrip() + "\n\n" if target.is_file() else ""
        return target, before + _block(inner), note
    full = _fill((TEMPLATES / "base" / "CLAUDE.md").read_text(encoding="utf-8"), facts)
    return target, full.rstrip() + "\n\n" + (_fill(extra, facts).rstrip() + "\n\n" if extra else "") + _block(snippet), ""


def make_plan(path: Path, template: str = "base", tier: str = "", project_id: str = "", accepts: str = "",
              tracked: bool = False, sandbox: bool = False, mission: str = "", online: bool = True, test: str = "",
              lint: str = "") -> Plan:
    facts = detect.project(path, online=online)
    facts["mission"] = mission
    for key, value in (("tier", tier), ("id", project_id), ("accepts", accepts), ("test", test), ("lint", lint)):
        if value:
            facts[key] = value
    if not docs.ID.match(facts["id"]):
        raise config.ConfigError(f"'{facts['id']}' is not a valid id: lowercase words joined by '-' (use --id)")
    root = Path(facts["path"])
    if root == config.main_checkout():
        raise config.ConfigError("this is Atlas itself; it needs no onboarding")
    inside = [] if facts["git"] else detect.find_projects(root, limit=3)
    if inside:
        raise config.ConfigError(f"{root} is not a repository but a folder with repositories in it "
                                 f"({', '.join(str(p.relative_to(root)) for p in inside)}, ...). Connect one of those. If the folder "
                                 "really is one project, run `git init` in it first")
    known = core.load_projects().get(facts["id"])
    if known and core.project_dir(known).resolve() != root:
        raise config.ConfigError(f"the id '{facts['id']}' belongs to {core.project_dir(known)}; choose another with --id")
    plan = Plan(facts, template, tracked or facts["tracks_claude_folder"])
    if facts["tracks_claude_folder"] and not tracked:
        plan.notes.append("the project already tracks .claude/ in git, so git will show the new files as untracked and "
                          "CLAUDE.md as changed; commit them or not, as you like")
    chain = _chain(template)
    files: Dict[Path, Tuple[str, bool]] = {}
    for folder, manifest in chain:
        for entry in manifest["files"]:
            if facts["tier"] in entry.get("tiers", "SML"):
                source = folder / entry["src"]
                files[root / entry.get("dst", entry["src"])] = (
                    _fill(source.read_text(encoding="utf-8"), facts), source.stat().st_mode & 0o100 != 0)
    shared_path = root / ".claude" / "settings.json"
    shared = json.loads(files[shared_path][0])
    for _, manifest in chain:
        _merge_settings(shared, manifest.get("settings", {}))
    files[shared_path] = (json.dumps(shared, indent=2) + "\n", False)
    for target, (content, executable) in files.items():
        if target.exists():
            plan.kept.append(str(target.relative_to(root)))
        else:
            plan.write.append((target, content, executable))
    target, content, note = _claude_md(root, facts, plan.tracked, chain)
    if content:
        plan.new_claude_md = not target.is_file()
        plan.write.append((target, content, False))
    if note:
        plan.notes.append(note)

    settings_path = root / ".claude" / "settings.local.json"
    settings = guard.read_settings(settings_path)
    before = json.dumps(settings, sort_keys=True)
    marker = root / ".claude" / "atlas-path"
    old_home = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
    if old_home:  # Atlas was moved: point the hooks to the new place instead of adding them a second time
        settings = json.loads(json.dumps(settings, ensure_ascii=False).replace(
            f"{old_home}/hooks/", f"{config.main_checkout()}/hooks/"))
    ours = local_settings(facts["id"])
    _merge_hooks(settings, ours["hooks"])
    if ".claude/settings.json" in plan.kept:  # their settings.json stays, so the project hooks go to the local file
        theirs = shared_path.read_text(encoding="utf-8")
        if theirs != files[shared_path][0]:
            _merge_hooks(settings, shared["hooks"], elsewhere=theirs)
            plan.notes.append("your .claude/settings.json stays as it is; compare its permissions with "
                              "templates/base/.claude/settings.json")
    if "statusLine" not in settings and "statusLine" in guard.read_settings(config.claude_config_dir() / "settings.json"):
        plan.notes.append("your own status line stays, so sessions here do not log the plan limits that `atlas budget` reads; "
                          "hub sessions do")
    else:
        settings.setdefault("statusLine", ours["statusLine"])
    earlier = _load_record(facts["id"])["settings"]
    neighbours = guard.private_neighbours(facts["id"], root)
    plan.added = {"deny": guard.replace_denies(settings, earlier.get("deny", []), guard.read_denies(facts["id"], root))}
    if neighbours:
        plan.notes.append(f"sessions here may not read {len(neighbours)} other private project(s): deny rules in "
                          "settings.local.json, delete the ones you do not want (a later onboarding adds them again)")
    weak = [f for f in [*neighbours, *([root] if facts["accepts"] == "private" else [])] if guard.unprotected(f)]
    if weak:
        plan.notes.append(f"NOT protected: {', '.join(map(str, weak))}. Claude Code's rules do not match a backslash in a folder "
                          "name, so other sessions can read it, and the hub can edit it. Rename the folder")
    unchanged = "sandbox" in settings and settings["sandbox"] == earlier.get("sandbox")
    if unchanged or (sandbox and "sandbox" not in settings):
        plan.added["sandbox"] = settings["sandbox"] = _sandbox(neighbours)
        plan.notes.append("sandbox: Bash may write only to the project and caches and reach only the listed domains. "
                          "On Linux it needs bubblewrap and socat")
    elif "sandbox" not in settings:
        plan.notes.append("Claude Code's sandbox stays off; --sandbox turns it on")
    if json.dumps(settings, sort_keys=True) != before:
        plan.write.append((settings_path, json.dumps(settings, indent=2) + "\n", False))
    plan.write.append((marker, str(config.main_checkout()) + "\n", False))
    if not facts["git"]:
        plan.notes.append("not a git repository: consider `git init`, the working rules rely on small commits")
    if facts["visibility"] == "unknown":
        plan.notes.append("could not tell whether the repository is public; it is treated as public (--accepts private "
                          "changes that)")
    if facts["accepts"] == "private":
        others = []
        for pid, project in sorted(core.load_projects().items()):
            if pid == facts["id"] or guard.nested(core.project_dir(project).resolve(), root):
                continue
            try:
                closed = f"Read({guard.pattern(root)})" in guard.denies(guard.read_settings(_local_settings_path(project)))
            except config.ConfigError as exc:  # the other project's problem must not stop this one
                plan.notes.append(f"could not check whether {pid} may read this project: {exc}")
                continue
            if not closed:
                others.append(pid)
        if others:
            plan.notes.append(f"already connected projects may still read this one: {', '.join(others)}. To close that, run "
                              "`atlas onboard PATH --apply` for them again")
    if not facts["test"]:
        plan.notes.append("no test command found: give it with --test, 'evidence before claims' needs one")
    return plan


def excluded(plan: Plan) -> List[str]:
    return ALWAYS_EXCLUDED if plan.tracked else [*ALWAYS_EXCLUDED, ".claude/"]


def _verb(target: Path) -> str:
    if not target.exists():
        return "write "
    return {"CLAUDE.md": "append", "settings.local.json": "merge "}.get(target.name, "update")


def todos(plan: Plan) -> List[str]:
    """`file:line: text` for every gap left in a CLAUDE.md that Atlas wrote."""
    root = Path(plan.facts["path"])
    return [f"{target.relative_to(root)}:{number}: {line.strip()}" for target, content, _ in plan.write
            if target.name == "CLAUDE.md" and plan.new_claude_md
            for number, line in enumerate(content.splitlines(), 1) if "TODO" in line]


def describe(plan: Plan) -> str:
    facts, root = plan.facts, Path(plan.facts["path"])
    remotes = ", ".join(f"{name} {url}" for name, url in facts["remotes"].items()) or "none"
    lines = [f"Project {facts['id']}  ({root})", f"  remotes: {remotes}",
             f"  visibility {facts['visibility']} → accepts {facts['accepts']} messages · tier {facts['tier']} "
             f"({facts['commits']} commits, {facts['contributors']} contributors)",
             f"  {', '.join(facts['languages']) or 'no code found'} · tests: {facts['test'] or '?'} · lint: "
             f"{facts['lint'] or '?'} · CI: {facts['ci'] or 'none'} · submodules: {facts['submodules']}", "",
             f"Template {plan.template}, " + ("files meant to be committed (notes/ and the hub mail stay local)" if plan.tracked else
                                              "files stay local (added to .git/info/exclude)")]
    lines += [f"  {_verb(target)}  {target.relative_to(root)}" for target, _, _ in plan.write]
    lines += [f"  keep   {name} (exists)" for name in plan.kept]
    return "\n".join(lines + [f"  note   {note}" for note in plan.notes])


def _exclude(root: Path, entries: List[str]) -> None:
    git_dir = detect.run(["git", "-C", str(root), "rev-parse", "--git-common-dir"])
    prefix = detect.run(["git", "-C", str(root), "rev-parse", "--show-prefix"])
    if not git_dir:
        return
    path = (root / git_dir).resolve() / "info" / "exclude"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    missing = [f"/{prefix}{e}" for e in entries if f"/{prefix}{e}" not in text.splitlines()]
    if missing:
        path.write_text(text.rstrip("\n") + "\n# Atlas (local only)\n" + "\n".join(missing) + "\n", encoding="utf-8")


def registry_entry(facts: Dict[str, Any], dispatch: str) -> str:
    today = datetime.date.today().isoformat()
    return docs.header({
        "id": facts["id"], "kind": "project", "title": facts.get("mission") or Path(facts["path"]).name,
        "path": facts["path"], "tier": facts["tier"], "status": "active", "accepts": facts["accepts"],
        "dispatch": dispatch, "dispatch_tasks": ["session"] if dispatch == "allowed" else [], "onboarded": "yes",
        "scope": "private", "verified": today, "source": "atlas onboard",
    }) + "Remotes: " + (", ".join(facts["remotes"]) or "none") + "\n"


def _record_path(project_id: str) -> Path:
    return core.state_dir() / "onboarded" / f"{project_id}.json"


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _load_record(project_id: str) -> Dict[str, Any]:
    path = _record_path(project_id)
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    # the first version of Atlas stored only the files, without the two keys
    return data if "files" in data else {"files": data, "settings": {}}


def _record(plan: Plan) -> None:
    """What Atlas wrote, so that `atlas disconnect` can remove exactly what nobody changed."""
    root, path = Path(plan.facts["path"]), _record_path(plan.facts["id"])
    record = _load_record(plan.facts["id"])
    record["settings"].update(plan.added)
    for target, content, _ in plan.write:
        # files with somebody else's text in them are handled by content
        if target.name != "settings.local.json" and (target.name != "CLAUDE.md" or plan.new_claude_md):
            record["files"][str(target.relative_to(root))] = _digest(content.encode("utf-8"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=1), encoding="utf-8")


def _without_block(text: str) -> str:
    before, _, rest = text.partition(SNIPPET_BEGIN)
    return (before.rstrip() + "\n" + rest.partition(SNIPPET_END)[2].lstrip("\n")).lstrip("\n") if rest else text


def _without_ours(settings: Dict[str, Any], added: Dict[str, Any], old_home: str = "") -> Dict[str, Any]:
    """Without Atlas's hooks, status line, deny rules and, if nobody changed it, its sandbox. `old_home`: where Atlas lay when
    it wrote them."""
    ours = [f"{home}/hooks/" for home in {str(config.main_checkout()), old_home} if home]
    ours += [".claude/hooks/session_start.sh", ".claude/tools/check_decisions.py"]
    mine = lambda value: any(mark in json.dumps(value, ensure_ascii=False) for mark in ours)  # noqa: E731
    hooks = {event: [g for g in groups if not mine(g)] for event, groups in settings.get("hooks", {}).items()}
    out = {k: v for k, v in settings.items() if k not in ("hooks", "statusLine")}
    if any(hooks.values()):
        out["hooks"] = {event: groups for event, groups in hooks.items() if groups}
    if "statusLine" in settings and not mine(settings["statusLine"]):
        out["statusLine"] = settings["statusLine"]
    if "sandbox" in out and out["sandbox"] == added.get("sandbox"):
        del out["sandbox"]
    guard.replace_denies(out, added.get("deny", []), [])
    return out


def _dangling(root: Path, text: str, removed: List[Path]) -> List[str]:
    """Numbers of the lines that still name a file this disconnect removes."""
    names = [str(p.relative_to(root)) for p in removed if root in p.parents]
    return [str(n) for n, line in enumerate(text.splitlines(), 1) if any(name in line for name in names)
            or "atlas.sh" in line]


def _local_settings_path(project: docs.Doc) -> Path:
    return core.project_dir(project) / ".claude" / "settings.local.json"


def _forget(project_id: str, root: Path, lines: List[str]) -> Dict[str, Tuple[Path, Dict[str, Any], Dict[str, Any]]]:
    """The other projects whose settings hold a rule Atlas added against `root`: id -> (file, new settings, new record).
    What has to be done by hand goes to `lines`."""
    rule, out = f"Read({guard.pattern(root)})", {}
    for pid, project in core.load_projects().items():
        path, record = _local_settings_path(project), _load_record(pid)
        ours, sandbox = record["settings"].get("deny", []), record["settings"].get("sandbox")
        if pid == project_id or not path.is_file() or rule not in ours:
            continue
        try:
            settings = guard.read_settings(path)
        except config.ConfigError as exc:  # one project's broken file must not hold up another
            lines.append(f"edit    {path}: remove the rule {rule} yourself, Atlas cannot read the file: {exc}")
            continue
        before = json.dumps(settings)
        guard.replace_denies(settings, [rule], [])  # only this one: the user may have deleted others
        record["settings"]["deny"] = [r for r in ours if r != rule]
        if sandbox and settings.get("sandbox") == sandbox:
            sandbox["filesystem"]["denyRead"] = [f for f in sandbox["filesystem"]["denyRead"] if f != str(root)]
            settings["sandbox"] = sandbox
        if json.dumps(settings) == before:
            continue
        out[pid] = (path, settings, record)
    return out


def disconnect(project_id: str, do_it: bool) -> List[str]:
    """Undo an onboarding: remove the files Atlas wrote and nobody changed, its hooks, its CLAUDE.md block and its registry entry."""
    project = core.get_project(project_id)
    root, record = core.project_dir(project), _load_record(project_id)
    lines, remove = [], []
    for name, digest in record["files"].items():
        path = root / name
        if path.is_file() and _digest(path.read_bytes()) == digest:
            remove.append(path)
        elif path.is_file() and path.name != "CLAUDE.md":
            lines.append(f"keep    {name} (changed since)")
    rewrite: Dict[Path, str] = {}
    for path in (root / "CLAUDE.md", root / ".claude" / "CLAUDE.md"):
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        if SNIPPET_BEGIN in text and path not in remove:
            rest = _without_block(text)
            if rest.strip():
                rewrite[path] = rest
            else:
                remove.append(path)
    for path, text in rewrite.items():
        numbers = _dangling(root, text, remove)
        if numbers:
            lines.append(f"edit    {path}: your version stays, but these lines still name tools that go: {', '.join(numbers)}")
    local = root / ".claude" / "settings.local.json"
    if local.is_file():
        before = guard.read_settings(local)
        marker = root / ".claude" / "atlas-path"
        old_home = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
        after = _without_ours(before, record["settings"], old_home)
        if "sandbox" in after:
            lines.append(f"keep    the sandbox in {local} (yours, or changed since): Bash stays restricted until you remove it")
        if not after:
            remove.append(local)
        elif after != before:
            rewrite[local] = json.dumps(after, indent=2) + "\n"
    git_dir = detect.run(["git", "-C", str(root), "rev-parse", "--git-common-dir"])
    push_hook = (root / git_dir).resolve() / "hooks" / "pre-push" if git_dir else root / "none"
    if push_hook.is_file() and "/.claude/tools/pre_push_scan.sh" in push_hook.read_text(encoding="utf-8", errors="replace"):
        if len(push_hook.read_text(encoding="utf-8").splitlines()) <= 2:
            remove.append(push_hook)
        else:
            lines.append(f"edit    {push_hook}: remove the line with pre_push_scan.sh yourself")
    lines = [f"remove  {p}" for p in [*remove, project.path]] + [f"rewrite {p} (without the Atlas part)" for p in rewrite] + lines
    others = _forget(project_id, root.resolve(), lines)
    lines += [f"rewrite {path} (without the rule against reading {project_id})" for path, _, _ in others.values()]
    if do_it:
        for path in remove:
            path.unlink()
        for path, text in rewrite.items():
            path.write_text(text, encoding="utf-8")
        for folder in sorted({p for top in (".claude", "notes") for p in [root / top, *(root / top).rglob("*")] if p.is_dir()},
                             key=lambda p: -len(p.parts)):
            if not any(folder.iterdir()):
                folder.rmdir()
        for pid, (path, settings, theirs) in others.items():
            path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
            _record_path(pid).write_text(json.dumps(theirs, indent=1), encoding="utf-8")
        _record_path(project_id).unlink(missing_ok=True)
        project.path.unlink()
    lines.append("The lines '# Atlas (local only)' in .git/info/exclude stay: they keep your remaining notes out of git.")
    return lines


def apply(plan: Plan, dispatch: str = "ask") -> Path:
    if dispatch not in docs.DISPATCH_LEVELS:
        raise config.ConfigError(f"dispatch must be one of {', '.join(sorted(docs.DISPATCH_LEVELS))}")
    root = Path(plan.facts["path"])
    _exclude(root, excluded(plan))
    for target, content, executable in plan.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.name == "settings.local.json":
            shutil.copy2(target, target.with_name(target.name + ".bak"))
        target.write_text(content, encoding="utf-8")
        if executable:
            target.chmod(0o755)
    for box in ("inbox", "outbox"):
        (root / core.MAIL_FOLDER / box).mkdir(parents=True, exist_ok=True)
    _record(plan)
    entry = core.projects_dir() / f"{plan.facts['id']}.md"
    entry.parent.mkdir(parents=True, exist_ok=True)
    if not entry.exists():  # your own changes to the registry entry survive a second onboarding
        entry.write_text(registry_entry(plan.facts, dispatch), encoding="utf-8")
    return entry
