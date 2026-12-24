#!/usr/bin/env python3
"""Look for private strings in a git repository: the files git would publish, or with --history every version.

usage: scan_private.py [REPO] [--history] [--terms FILE]

Checks built-in patterns (tokens, private keys, home folders, email addresses) and your own terms, one regex per line,
case-insensitive, from --terms and from <git dir>/info/private-terms. Lines in <git dir>/info/known-private-hits are
accepted. --history also reads commit messages and author addresses. Secrets are printed shortened.
Exit code: 0 nothing found, 1 findings, 2 the scan could not run.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Set, Tuple

SECRETS = {
    "private key": rb"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "token": rb"\b(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|glpat-[\w-]{20,}"
             rb"|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|xox[abprs]-[A-Za-z0-9-]{10,}|hf_[A-Za-z0-9]{30,})",
}
# Placeholders people use in documentation are fine: /Users/you, /home/user, name@example.com
PERSONAL = {
    "home folder": rb"(?:/Users/|/home/)(?!(?:you|user|username|name|me|runner|Shared)\b)[A-Za-z0-9._-]{2,}",
    "email": rb"\b[A-Za-z0-9][A-Za-z0-9._%+-]*@(?!example\.|users\.noreply\.)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b",
}
NOT_EMAIL = re.compile(rb"^git@|\.(?:png|jpg|svg|service|timer|js|css)$", re.I)  # git@host remotes, name@2x.png, units
SHOWN_SECRET_CHARS = 6


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True).stdout


def load_lines(path: Path) -> List[str]:
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.is_file() else []


def patterns(files: List[Path]) -> List[Tuple[str, "re.Pattern[bytes]"]]:
    found = [(label, re.compile(p)) for label, p in {**SECRETS, **PERSONAL}.items()]
    for file in files:
        for line in load_lines(file):
            if not line.startswith("#"):
                found.append(("own term", re.compile(line.strip().encode("utf-8"), re.I)))
    return found


def findings(data: bytes, rules: List[Tuple[str, "re.Pattern[bytes]"]]) -> Iterator[Tuple[str, str]]:
    binary = b"\0" in data[:8000]
    for label, rule in rules:
        if binary and label != "own term":
            continue
        for match in {m.group(0) for m in rule.finditer(data)}:
            if label == "email" and NOT_EMAIL.search(match):
                continue
            text = match.decode("utf-8", "replace")
            yield label, text[:SHOWN_SECRET_CHARS] + "..." if label in SECRETS else text


def published_files(repo: Path) -> Iterator[Tuple[str, bytes]]:
    """Tracked files and new files that are not ignored."""
    for name in git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split(b"\0"):
        path = repo / name.decode("utf-8", "surrogateescape")
        if name and path.is_file() and not path.is_symlink():
            yield str(path.relative_to(repo)), path.read_bytes()


def history(repo: Path) -> Iterator[Tuple[str, bytes]]:
    paths: Dict[str, Set[str]] = {}
    for line in git(repo, "rev-list", "--all", "--objects").decode("utf-8", "replace").splitlines():
        sha, _, path = line.partition(" ")
        paths.setdefault(sha, set()).add(path)
    with subprocess.Popen(["git", "-C", str(repo), "cat-file", "--batch"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as process:
        for sha, names in paths.items():
            process.stdin.write(sha.encode() + b"\n")
            process.stdin.flush()
            _, kind, size = process.stdout.readline().split()
            data = process.stdout.read(int(size))
            process.stdout.read(1)
            if kind == b"blob":
                for name in sorted(names):
                    yield name, name.encode("utf-8", "replace") + b"\n" + data
            elif kind == b"commit":
                yield f"<commit {sha[:10]}>", data
        process.stdin.close()


def scan(repo: Path, whole_history: bool, term_files: List[Path]) -> List[str]:
    git_dir = (repo / git(repo, "rev-parse", "--git-common-dir").decode().strip()).resolve()
    rules = patterns([*term_files, git_dir / "info" / "private-terms"])
    accepted = set(load_lines(git_dir / "info" / "known-private-hits"))
    found: Set[str] = set()
    for name, data in history(repo) if whole_history else published_files(repo):
        found.update(f"{label}: {text}  in {name}" for label, text in findings(data, rules))
    return sorted(found - accepted)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repo", nargs="?", default=".")
    parser.add_argument("--history", action="store_true")
    parser.add_argument("--terms", action="append", type=Path, default=[])
    args = parser.parse_args()
    try:
        missing = [str(t) for t in args.terms if not t.is_file()]
        if missing:
            raise ValueError(f"no such terms file: {', '.join(missing)}")
        root = Path(git(Path(args.repo), "rev-parse", "--show-toplevel").decode().strip())
        found = scan(root, args.history, args.terms)
    except (OSError, ValueError, re.error, subprocess.CalledProcessError) as exc:
        detail = exc.stderr.decode("utf-8", "replace").strip() if isinstance(exc, subprocess.CalledProcessError) else exc
        print(f"scan_private: {detail}", file=sys.stderr)
        return 2
    print("\n".join([*found, f"{len(found)} finding(s) in {'the whole history' if args.history else 'the current files'}"]))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
