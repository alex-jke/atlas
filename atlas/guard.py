"""Permission rules that keep sessions apart: the hub cannot edit projects, projects cannot read other private projects.

Claude Code applies them to its file tools and to the file commands it recognises in Bash. They prevent mistakes; they are
not a security boundary (that is the sandbox). A deny rule beats every allow rule, so none of them may cover the hub itself.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

from . import config, core, detect


def pattern(folder: Path) -> str:
    """The folder and everything in it, in the path syntax of permission rules: ~/... or //absolute."""
    try:
        prefix, rest = "~/", str(folder.relative_to(Path.home()))
    except ValueError:
        prefix, rest = "/", str(folder)
    # A folder may be called a[1]. A `?` stays: Claude Code does not match an escaped one, and unescaped it matches itself.
    return prefix + re.sub(r"([\\*\[\]])", r"\\\1", rest) + "/**"


def unprotected(folder: Path) -> bool:
    """No form of a rule was found that matches a backslash in a path."""
    return "\\" in str(folder)


def nested(a: Path, b: Path) -> bool:
    """The same folder, or one inside the other: a deny rule for one would hit the other too."""
    return a == b or a in b.parents or b in a.parents


def read_settings(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise config.ConfigError(f"{path} is not valid JSON ({exc}); fix it first") from exc
    rules = settings.get("permissions", {}) if isinstance(settings, dict) else None
    if not isinstance(rules, dict) or not isinstance(rules.get("deny", []), list):
        raise config.ConfigError(f"{path} does not have the form of Claude Code settings; fix it first")
    return settings


def denies(settings: Dict[str, Any]) -> List[str]:
    return settings.get("permissions", {}).get("deny", [])


def replace_denies(settings: Dict[str, Any], old: List[str], new: List[str]) -> List[str]:
    """Swap the rules Atlas added earlier for the current ones. Returns those that are Atlas's: a rule the user already had
    is not among them, so it is never removed later."""
    present = denies(settings)
    users = [r for r in present if r not in old]
    ours = [r for r in new if r not in users]
    # rules that stay keep their place, so an unchanged set leaves the file unchanged
    rules = [r for r in present if r in users or r in ours] + [r for r in ours if r not in present]
    if rules == present:
        return ours
    if rules:
        settings.setdefault("permissions", {})["deny"] = rules
    else:
        del settings["permissions"]["deny"]
        if not settings["permissions"]:
            del settings["permissions"]
    return ours


def private_neighbours(project_id: str, root: Path) -> List[Path]:
    """Folders of the other connected projects that accept private messages."""
    folders = [core.project_dir(p).resolve() for pid, p in sorted(core.load_projects().items())
               if pid != project_id and p.get("accepts") == "private"]
    return [f for f in folders if not nested(f, root)]


def read_denies(project_id: str, root: Path) -> List[str]:
    return [f"Read({pattern(f)})" for f in private_neighbours(project_id, root)]


def hub_denies() -> List[str]:
    """Edit and Write rules for every repository in the projects folder and every connected project."""
    hub = config.main_checkout().resolve()
    folders = {p.resolve() for p in [*detect.find_projects(config.code_root()), *core.project_paths().values()]}
    return [f"{tool}({pattern(f)})" for f in sorted(folders) if not nested(f, hub) for tool in ("Edit", "Write")]


def refresh_hub() -> int:
    """Write the current rules into the hub's settings.local.json; the number of projects they cover."""
    path, record = config.hub_settings_path(), core.state_dir() / "hub-denies.json"
    old = json.loads(record.read_text(encoding="utf-8")) if record.exists() else []
    settings, new = read_settings(path), hub_denies()
    before = json.dumps(settings)
    ours = replace_denies(settings, old, new)
    if json.dumps(settings) != before:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    record.write_text(json.dumps(ours, indent=1), encoding="utf-8")
    return len(new) // 2
