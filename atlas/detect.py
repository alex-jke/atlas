"""What this machine and a project folder look like. Read-only; nothing here leaves the machine."""
from __future__ import annotations

import datetime
import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, docs, schedule

TOOLS = ("git", "gh", "glab", "claude", "agy", "gemini", "codex", "ollama", "uv", "node", "docker", "pandoc", "jq",
         "tmux", "nvidia-smi", "pdftotext", "cc")
CODE_FOLDERS = ("code", "Code", "Documents/code", "Documents/GitHub", "projects", "Projects", "src", "dev", "Developer",
                "git", "repos", "work", "workspace")
SKIP_FOLDERS = {"node_modules", "venv", "build", "dist", "target", "Library", "__pycache__"}
SCAN_DEPTH = 4
SCAN_LIMIT = 200
LANGUAGES = {".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript", ".rs": "Rust", ".go": "Go",
             ".swift": "Swift", ".java": "Java", ".kt": "Kotlin", ".c": "C", ".cpp": "C++", ".cc": "C++", ".rb": "Ruby",
             ".cs": "C#", ".jl": "Julia", ".r": "R", ".tex": "LaTeX", ".sh": "Shell", ".ipynb": "Jupyter"}


def run(command: List[str], cwd: Optional[Path] = None, timeout: float = 15, env: Optional[dict] = None) -> str:
    """stdout, or '' when the command is missing, fails or takes too long."""
    try:
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, errors="replace", timeout=timeout,
                                env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


# ---------------------------------------------------------------- machine

def _os_name() -> str:
    if platform.system() == "Darwin":
        return f"macOS {platform.mac_ver()[0]}"
    if platform.system() == "Linux":
        try:
            text = Path("/etc/os-release").read_text()
            name = re.search(r'^PRETTY_NAME="?([^"\n]+)', text, re.M)
            return name[1] if name else "Linux"
        except OSError:
            return "Linux"
    return platform.system()


def config_dirs() -> List[str]:
    """Claude config folders in the home folder; people with two accounts have two."""
    home, active = Path.home(), os.environ.get("CLAUDE_CONFIG_DIR")
    found = [p for p in sorted(home.glob(".claude*"))
             if p.is_dir() and ((p / "projects").exists() or (p / "settings.json").exists())]
    if active and Path(active).expanduser().is_dir():  # the one in use now comes first
        first = Path(active).expanduser()
        found = [first, *[p for p in found if not p.samefile(first)]]
    return [f"~/{p.relative_to(home)}" if home in p.parents else str(p) for p in found]


def plan_type() -> Dict[str, str]:
    """Only the kind of login and the plan's name; the command also prints an email and ids, which are dropped here."""
    try:
        data = json.loads(run([config.load()["claude"]["command"], "auth", "status", "--json"], env=config.claude_env())
                          or "{}")
    except ValueError:
        data = {}
    return {"login": str(data.get("authMethod") or "unknown"), "plan": str(data.get("subscriptionType") or "none reported")}


def code_folders() -> List[str]:
    """Folders that hold git repositories, the folder Atlas lies in first."""
    home, found = Path.home(), []
    for folder in [config.main_checkout().parent, *[home / name for name in CODE_FOLDERS]]:
        try:
            if folder == home or not folder.is_dir() or any(folder.samefile(f) for f in found):
                continue
            count = len(find_projects(folder, limit=3))
        except OSError:
            continue
        if count:
            found.append(folder)
    return [str(f).replace(str(home), "~", 1) for f in found]


def find_projects(root: Path, limit: int = SCAN_LIMIT) -> List[Path]:
    """Git repositories below root, without looking inside a repository."""
    found: List[Path] = []

    def walk(folder: Path, depth: int) -> None:
        if len(found) >= limit:
            return
        try:
            children = sorted(p for p in folder.iterdir() if p.is_dir() and not p.is_symlink())
        except OSError:
            return
        if (folder / ".git").exists() and folder != root:
            if not (folder / "atlas" / "onboard.py").is_file():  # Atlas itself, or another copy of it
                found.append(folder)
            return
        if depth < SCAN_DEPTH:
            for child in children:
                if not child.name.startswith(".") and child.name not in SKIP_FOLDERS:
                    walk(child, depth + 1)

    walk(root.expanduser(), 0)
    return found


def machine() -> Dict[str, Any]:
    tools = {name: bool(shutil.which(name)) for name in TOOLS}
    desktop = platform.system() == "Darwin" or bool(shutil.which("notify-send"))
    return {"os": _os_name(), "scheduler": schedule.detect(), "notify": "desktop" if desktop else "none",
            "tools": [name for name, there in tools.items() if there],
            "claude_version": run([config.load()["claude"]["command"], "--version"]).split(" ")[0] or "not found",
            "claude_config_dirs": config_dirs(), **plan_type(), "code_folders": code_folders(),
            "python": platform.python_version()}


# ---------------------------------------------------------------- project

def _git(path: Path, *args: str) -> str:
    return run(["git", "-C", str(path), *args])


def remotes(path: Path) -> Dict[str, str]:
    """Remote name -> URL without any user name or token in it."""
    out = {}
    for line in _git(path, "remote", "-v").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            out[parts[0]] = re.sub(r"^(https?://)[^/@]+@", r"\1", parts[1])
    return out


def _default_branch(path: Path) -> str:
    head = _git(path, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if head:
        return head.split("/", 1)[1]
    names = _git(path, "branch", "--format=%(refname:short)").splitlines()
    return next((n for n in ("main", "master") if n in names), _git(path, "branch", "--show-current") or "main")


def _make_has(path: Path, target: str) -> bool:
    makefile = path / "Makefile"
    return makefile.is_file() and re.search(rf"^{target}\s*:", makefile.read_text(errors="replace"), re.M) is not None


def _package_scripts(path: Path) -> Dict[str, str]:
    try:
        data = json.loads((path / "package.json").read_text())
        return data.get("scripts") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def commands(path: Path) -> Dict[str, str]:
    """Best guess for the test and lint commands; '' when nothing points to one."""
    pyproject = (path / "pyproject.toml").read_text(errors="replace") if (path / "pyproject.toml").is_file() else ""
    prefix = "uv run " if (path / "uv.lock").exists() else "poetry run " if (path / "poetry.lock").exists() else ""
    scripts = _package_scripts(path)
    node = "pnpm" if (path / "pnpm-lock.yaml").exists() else "yarn" if (path / "yarn.lock").exists() else "npm"
    has_python_tests = any((path / d).is_dir() for d in ("tests", "test"))
    test = ("make test" if _make_has(path, "test") else
            f"{node} test" if "test" in scripts else
            f"{prefix}pytest -q" if "pytest" in pyproject or (pyproject and has_python_tests) else
            "python3 -m unittest discover -s tests" if has_python_tests and any((path / "tests").glob("test_*.py")) else
            "cargo test" if (path / "Cargo.toml").exists() else
            "go test ./..." if (path / "go.mod").exists() else
            "swift test" if (path / "Package.swift").exists() else
            "./gradlew test" if (path / "gradlew").exists() else
            "mvn test" if (path / "pom.xml").exists() else "")
    lint = ("make lint" if _make_has(path, "lint") else
            f"{node} run lint" if "lint" in scripts else
            f"{prefix}ruff check ." if "ruff" in pyproject or (path / "ruff.toml").exists() else
            "cargo clippy" if (path / "Cargo.toml").exists() else
            "go vet ./..." if (path / "go.mod").exists() else "")
    return {"test": test, "lint": lint}


def _ci(path: Path) -> str:
    for file, name in ((".github/workflows", "GitHub Actions"), (".gitlab-ci.yml", "GitLab CI"),
                       (".circleci", "CircleCI"), ("Jenkinsfile", "Jenkins"), (".woodpecker.yml", "Woodpecker")):
        if (path / file).exists():
            return name
    return ""


def _visibility(path: Path, urls: Dict[str, str], online: bool) -> str:
    """public, private, local (no remote) or unknown."""
    if not urls:
        return "local"
    if online and any("github.com" in u for u in urls.values()) and shutil.which("gh"):
        answer = run(["gh", "repo", "view", "--json", "visibility", "--jq", ".visibility"], cwd=path, timeout=10)
        if answer:
            return "public" if answer.lower() == "public" else "private"
    return "unknown"


def suggest_id(path: Path) -> str:
    return re.sub(r"[^a-z0-9]+", "-", path.name.lower()).strip("-") or "project"


def project(path: Path, online: bool = True) -> Dict[str, Any]:
    path = path.expanduser().resolve()
    if not path.is_dir():
        raise config.ConfigError(f"{path} is not a folder")
    is_git = bool(_git(path, "rev-parse", "--is-inside-work-tree"))
    urls = remotes(path) if is_git else {}
    files = _git(path, "ls-files").splitlines() if is_git else \
        [os.path.join(d, f) for d, _, fs in os.walk(path) for f in fs
         if not d.startswith((str(path / ".claude"), str(path / "notes")))][:5000]
    counts: Dict[str, int] = {}
    for name in files:
        language = LANGUAGES.get(Path(name).suffix.lower())
        if language:
            counts[language] = counts.get(language, 0) + 1
    commits = int(_git(path, "rev-list", "--count", "HEAD") or 0) if is_git else 0
    people = len(_git(path, "shortlog", "-sn", "HEAD").splitlines()) if commits else 0
    visibility = _visibility(path, urls, online)
    # A private-only message must never reach a repo that may be public, so "unknown" counts as public.
    accepts = "private" if visibility in ("private", "local") else "public"
    return {"path": str(path), "id": suggest_id(path), "git": is_git, "remotes": urls,
            "default_branch": _default_branch(path) if is_git else "", "visibility": visibility, "accepts": accepts,
            "languages": sorted(counts, key=lambda k: -counts[k])[:4], "commits": commits, "contributors": people,
            "submodules": len(_git(path, "submodule", "status").splitlines()) if is_git else 0,
            "ci": _ci(path), **commands(path), "tier": "L" if people > 2 or commits > 500 else "M" if commits > 40 else "S",
            "has_claude_md": (path / "CLAUDE.md").is_file(),
            "tracks_claude_folder": bool(_git(path, "ls-files", ".claude")) if is_git else False}


def inventory_entry(name: str, owner: str) -> str:
    """The inventory as a kb entry of kind machine, ready for local/kb/machine.NAME.md."""
    return docs.header({"id": f"machine.{name}", "kind": "machine", "title": f"This machine ({name})", "scope": "private",
                        "verified": datetime.date.today().isoformat(), "source": f"atlas inventory --entry {name}",
                        "owner": owner}) + "\n".join(f"- {line}" for line in inventory().splitlines())


def inventory() -> str:
    """Facts for a kb entry of kind machine. No user name, host name or serial number."""
    lines = [f"os: {_os_name()}", f"kernel: {platform.release()} {platform.machine()}", f"cpus: {os.cpu_count()}"]
    if platform.system() == "Darwin":
        lines += [f"chip: {run(['sysctl', '-n', 'machdep.cpu.brand_string'])}",
                  f"ram_gb: {int(run(['sysctl', '-n', 'hw.memsize']) or 0) // 2**30}"]
    elif Path("/proc/meminfo").exists():
        memory = re.search(r"MemTotal:\s+(\d+)", Path("/proc/meminfo").read_text())
        lines.append(f"ram_gb: {int(memory[1]) // 2**20 if memory else '?'}")
    gpus = run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"])
    lines += [f"gpu: {line}" for line in gpus.splitlines()]
    lines.append(f"disk_free_gb: {shutil.disk_usage(Path.home()).free // 10**9}")
    for name in ("python3", *TOOLS):
        if shutil.which(name) and name not in ("nvidia-smi", "pdftotext", "tmux", "cc"):
            version = run([name, "--version"], timeout=10).splitlines()
            lines.append(f"tool.{name}: {version[0] if version else 'installed'}")
    return "\n".join(lines)
