"""Registry, knowledge base and mail. Files are the source of truth; local/state/index.sqlite is a rebuildable index."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sqlite3
import subprocess
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from . import config, docs, secrets, staleness
from .docs import Doc, FormatError

HUB = "hub"
MAIL_FOLDER = Path(".claude") / "hub"  # inside each project: inbox/, outbox/
DRIFT_SUFFIXES = {".md", ".json", ".sh", ".py"}
FIND_LIMIT = 20


def shipped_kb() -> Path:
    return config.CHECKOUT / "kb"


def kb_dirs() -> List[Path]:
    return [shipped_kb(), config.local() / "kb"]


def projects_dir() -> Path:
    return config.local() / "projects"


def incoming_dir() -> Path:
    return config.local() / "mail" / "incoming"


def reports_dir() -> Path:
    return config.local() / "reports"


def state_dir() -> Path:
    path = config.local() / "state"
    path.mkdir(parents=True, exist_ok=True)
    return path


def hub_handover() -> Path:
    return reports_dir() / "HANDOVER.md"


def markdown_files(directory: Path) -> List[Path]:
    return sorted(p for p in directory.rglob("*.md") if p.is_file()) if directory.is_dir() else []


def load_entries() -> List[Doc]:
    return [docs.read(p) for folder in kb_dirs() for p in markdown_files(folder)]


def load_projects() -> Dict[str, Doc]:
    found = {}
    for path in markdown_files(projects_dir()):
        doc = docs.read(path)
        found[doc.get("id")] = doc
    return found


def project_dir(project: Doc) -> Path:
    """`path` is absolute, starts with ~, or is relative to the projects folder."""
    path = Path(project.get("path")).expanduser()
    return path if path.is_absolute() else config.code_root() / path


def project_paths(with_hub: bool = False) -> Dict[str, Path]:
    paths = {pid: project_dir(p) for pid, p in load_projects().items()}
    if with_hub:
        paths[HUB] = config.main_checkout()
    return paths


def _innermost(folder: Path, paths: Dict[str, Path]) -> str:
    for parent in [folder, *folder.parents]:
        for pid, path in paths.items():
            try:
                if os.path.samefile(parent, path):  # not by name: macOS ignores upper and lower case
                    return pid
            except OSError:
                continue
    return ""


UNKNOWN = "?"  # a git repository that is not connected, for example a second clone of a project


def project_at(folder: Path) -> str:
    """The project `folder` belongs to, `hub`, UNKNOWN, or '' outside all repositories. A git worktree belongs to its repository."""
    folder = folder.resolve()
    try:
        paths = project_paths(with_hub=True)
    except FormatError:
        if _innermost(folder, {HUB: config.main_checkout()}):
            raise
        raise FormatError("a project entry is broken; run `atlas check` in the hub") from None  # the error quotes a line of it
    found = _innermost(folder, paths)
    if not found:
        try:
            result = subprocess.run(["git", "-C", str(folder), "rev-parse", "--git-common-dir"], capture_output=True, text=True)
            common = result.stdout.strip() if result.returncode == 0 else ""
        except OSError:
            common = ""
        if common:
            found = _innermost((folder / common).resolve().parent, paths) or UNKNOWN
        elif any((parent / ".git").exists() for parent in [folder, *folder.parents]):
            found = UNKNOWN  # a repository git cannot read
    return found


def readable(reader: str = "") -> List[Doc]:
    """All kb and project entries. For a project that accepts only public text (`reader`): the public kb entries and its own
    project entry."""
    try:
        entries, projects = load_entries(), load_projects()
    except FormatError:
        if reader:  # the error quotes a line of the file
            raise FormatError("an entry of the knowledge base is broken; run `atlas check` in the hub") from None
        raise
    if reader:
        return [e for e in entries if e.get("scope") == "public"] + [p for pid, p in projects.items() if pid == reader]
    return entries + list(projects.values())


def get_project(project_id: str) -> Doc:
    projects = load_projects()
    if project_id not in projects:
        raise FormatError(f"unknown project '{project_id}'. Registered: {', '.join(sorted(projects)) or 'none'} "
                          "(add one with `atlas onboard PATH`)")
    return projects[project_id]


def may_dispatch(project: Doc, task: str) -> bool:
    return project.get("dispatch") == "allowed" and task in project.get_list("dispatch_tasks")


# ---------------------------------------------------------------- check, index, find

def check() -> tuple:
    """(number of files checked, problems)."""
    errors: List[str] = []
    checked: List[Doc] = []

    def read(path: Path) -> Optional[Doc]:
        try:
            return docs.read(path)
        except FormatError as exc:
            errors.append(str(exc))
            return None

    for folder in kb_dirs():
        for path in markdown_files(folder):
            doc = read(path)
            if doc:
                checked.append(doc)
                errors += docs.validate_entry(doc)
                if folder == shipped_kb() and doc.get("scope") != "public":
                    errors.append(f"{path}: private entries belong in local/kb/, this folder is published")
    for path in markdown_files(projects_dir()):
        doc = read(path)
        if doc:
            checked.append(doc)
            errors += docs.validate_project(doc, project_dir(doc))
    seen: Dict[str, Path] = {}
    for doc in checked:
        doc_id = doc.get("id")
        if doc_id and doc_id in seen:
            errors.append(f"{doc.path}: id '{doc_id}' already used by {seen[doc_id]}")
        seen[doc_id] = doc.path
    for path in markdown_files(incoming_dir()):
        doc = read(path)
        if doc:
            errors += docs.validate_message(doc)
    errors += staleness.check_handover(hub_handover())
    return len(checked), errors


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(state_dir() / "index.sqlite")
    connection.execute("PRAGMA journal_mode=OFF")  # a rebuildable cache; some synced folders refuse the journal file
    return connection


def _has_fts(connection: sqlite3.Connection) -> bool:
    try:
        connection.execute("CREATE VIRTUAL TABLE IF NOT EXISTS fts_probe USING fts5(x)")
        connection.execute("DROP TABLE fts_probe")
        return True
    except sqlite3.OperationalError:
        return False


def build_index() -> int:
    entries = readable()
    connection = _connect()
    try:
        with connection:
            connection.execute("DROP TABLE IF EXISTS entries")
            connection.execute("DROP TABLE IF EXISTS entries_fts")
            connection.execute("CREATE TABLE entries (id TEXT PRIMARY KEY, kind TEXT, scope TEXT, title TEXT, "
                               "tags TEXT, path TEXT, body TEXT)")
            rows = [(d.get("id"), d.get("kind"), d.get("scope") or "private", d.get("title"),
                     " ".join(d.get_list("tags")), str(d.path), d.body) for d in entries]
            connection.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,?)", rows)
            if _has_fts(connection):
                connection.execute("CREATE VIRTUAL TABLE entries_fts USING fts5(id, title, tags, body)")
                connection.executemany("INSERT INTO entries_fts VALUES (?,?,?,?)",
                                       [(r[0], r[3], r[4], r[6]) for r in rows])
    finally:
        connection.close()
    return len(rows)


def find(query: str, kind: str = "", scope: str = "", reader: str = "") -> List[Dict[str, str]]:
    """`reader`: a project that accepts only public text, see `readable`."""
    allowed = [d.get("id") for d in readable(reader)] if reader else []
    build_index()  # milliseconds for a personal kb, and never stale
    connection = _connect()
    connection.row_factory = sqlite3.Row
    try:
        where, params = "", []
        for column, value in (("kind", kind), ("scope", scope)):
            if value:
                where += f" AND e.{column} = ?"
                params.append(value)
        if reader:
            where += f" AND e.id IN ({', '.join('?' * len(allowed))})"
            params += allowed
        fts = connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'entries_fts'").fetchone()
        if fts:
            # every word as a quoted prefix: "grant" finds "grants", and no word is read as FTS syntax
            terms = " ".join('"' + word.replace('"', "") + '"*' for word in query.split())
            rows = connection.execute(
                "SELECT e.* FROM entries_fts f JOIN entries e ON e.id = f.id "
                f"WHERE entries_fts MATCH ?{where} ORDER BY rank LIMIT {FIND_LIMIT}", [terms, *params]).fetchall()
        else:
            like = f"%{query}%"
            rows = connection.execute(
                "SELECT e.* FROM entries e WHERE (e.title LIKE ? OR e.body LIKE ? OR e.tags LIKE ? OR e.id LIKE ?)"
                f"{where} LIMIT {FIND_LIMIT}", [like, like, like, like, *params]).fetchall()
        return [dict(r) for r in rows]
    finally:
        connection.close()


# ---------------------------------------------------------------- mail

def _collected_path() -> Path:
    return state_dir() / "collected.json"


def collect() -> List[Path]:
    """Copy new or changed outbox messages from every project into local/mail/incoming/<project>/."""
    path = _collected_path()
    collected = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    copied: List[Path] = []
    for project_id, project in sorted(load_projects().items()):
        for message in markdown_files(project_dir(project) / MAIL_FOLDER / "outbox"):
            text = message.read_text(encoding="utf-8")
            key, digest = f"{project_id}/{message.name}", hashlib.sha256(text.encode("utf-8")).hexdigest()
            if collected.get(key) == digest:
                continue
            target = incoming_dir() / project_id / message.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            collected[key] = digest
            copied.append(target)
    path.write_text(json.dumps(collected, indent=1, sort_keys=True), encoding="utf-8")
    return copied


def send(project_id: str, message_path: Path) -> Path:
    """The only way Atlas writes into a project after onboarding: a validated message into its inbox."""
    project = get_project(project_id)
    text = message_path.read_text(encoding="utf-8")
    message = docs.parse(text, message_path)
    errors = docs.validate_message(message)
    if errors:
        raise FormatError("; ".join(errors))
    if message.get("to") not in (project_id, "all"):
        raise FormatError(f"message is addressed to '{message.get('to')}', not '{project_id}'")
    if project.get("accepts") == "public" and message.get("scope") != "public":
        raise FormatError(f"{project_id} accepts only public messages (anything in its context can reach a commit)")
    if secrets.has_token(text):
        raise FormatError("the message contains something that looks like a token or password; point to where it lives")
    target = project_dir(project) / MAIL_FOLDER / "inbox" / message_path.name
    if target.exists():
        raise FormatError(f"{target} already exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target


def unread(project_path: Path) -> List[Doc]:
    """Messages in the inbox; one broken file must not hide the others."""
    inbox = project_path / MAIL_FOLDER / "inbox"
    found = []
    for path in sorted(inbox.glob("*.md")) if inbox.is_dir() else []:
        try:
            found.append(docs.read(path))
        except FormatError:
            found.append(Doc(path, {"type": "?", "title": f"{path.name} (header unreadable)"}, ""))
    return found


def open_messages(project_id: str, path: Path) -> List[tuple]:
    """(message, answer) of inbox messages without a final answer; answer is '' or 'later'."""
    boxes = [path / MAIL_FOLDER / "outbox", incoming_dir() / project_id]
    boxes += sorted(path.glob(f".claude/worktrees/*/{MAIL_FOLDER}/outbox"))
    answered = staleness.answers(boxes)
    return [(d, answered.get(d.path.name, "")) for d in unread(path)
            if answered.get(d.path.name) not in ("applied", "declined")]


# ---------------------------------------------------------------- drift

def _harness_text(path: Path) -> str:
    """CLAUDE.md plus the harness files in .claude/, without the hub mail (it quotes practices) and worktrees."""
    files = [path / "CLAUDE.md"]
    claude = path / ".claude"
    skip = [path / MAIL_FOLDER, claude / "worktrees"]
    if claude.is_dir():
        files += [p for p in claude.rglob("*") if p.is_file() and p.suffix in DRIFT_SUFFIXES
                  and not any(s in p.parents for s in skip)]
    return "\n".join(f.read_text(encoding="utf-8", errors="replace") for f in files if f.is_file())


def _claude_files(path: Path) -> Iterable[Path]:
    return [p for p in (path / "CLAUDE.md", path / ".claude" / "CLAUDE.md") if p.is_file()]


def drift() -> str:
    projects, entries = load_projects(), load_entries()
    ids = sorted(projects)
    practices = sorted((e for e in entries if e.get("kind") == "practice" and e.meta.get("detect")),
                       key=lambda e: (e.get("status") != "adopted", e.get("id")))
    texts = {pid: _harness_text(project_dir(projects[pid])) for pid in ids}
    lines = [f"# Drift report ({datetime.date.today().isoformat()})", "",
             "✓ present · ✗ missing although the project's tier expects it · blank: not expected for the tier", "",
             "| practice | status | tiers | " + " | ".join(f"{i} ({projects[i].get('tier')})" for i in ids) + " |",
             "|---|---|---|" + "---|" * len(ids)]
    for practice in practices:
        pattern, tiers = re.compile(practice.get("detect"), re.IGNORECASE), practice.get_list("tiers")
        cells = []
        for pid in ids:
            expected = projects[pid].get("tier") in tiers and practice.get("status") == "adopted"
            cells.append("✓" if pattern.search(texts[pid]) else "✗" if expected else "")
        lines.append(f"| {practice.get('id').replace('practice.', '', 1)} | {practice.get('status')} | "
                     f"{''.join(tiers)} | " + " | ".join(cells) + " |")
    stale = []
    for entry in entries:
        for outdated in entry.get_list("outdated"):
            for pid in ids:
                for file in _claude_files(project_dir(projects[pid])):
                    for number, line in enumerate(file.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                        if outdated and outdated in line:
                            stale.append(f"- {pid} `{file.name}:{number}` says \"{outdated}\" → see `{entry.get('id')}`")
    lines += ["", "## Stale copied facts", "", *(stale or ["none found"])]
    report = "\n".join(lines) + "\n"
    reports_dir().mkdir(parents=True, exist_ok=True)
    (reports_dir() / "drift.md").write_text(report, encoding="utf-8")
    return report
