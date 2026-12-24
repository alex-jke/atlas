#!/usr/bin/env python3
"""Which Python files can the entry points actually reach? Static import graph (ast), no code is executed.

Research code collects dead branches; this shows which files matter for the results. Imports are resolved against the
repository root and the code folder, because code often imports a package both ways. Not seen: dynamic imports (importlib, __import__) and files only run by shell scripts or
notebooks; the report lists files that use dynamic imports so they can be checked by hand.

usage: live_code.py ENTRY.py [ENTRY.py ...]   -> Markdown report on stdout   (code folder: LIVE_CODE_DIR, default src)
"""
from __future__ import annotations

import ast
import os
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CODE_DIR = REPO / os.environ.get("LIVE_CODE_DIR", "src")
IMPORT_ROOTS = (REPO, CODE_DIR)
DYNAMIC_IMPORT_MARKERS = ("importlib", "__import__(")
LOOSE_FILES = "(files directly in the code folder)"


@dataclass
class Graph:
    edges: dict[Path, set[Path]] = field(default_factory=dict)
    dynamic: set[Path] = field(default_factory=set)


def module_files(dotted: str) -> set[Path]:
    """Every file a dotted module name can refer to under the import roots (empty if it is not ours).

    All matches, not the first: which root wins depends on sys.path at run time, and a missed file would be reported dead.
    """
    parts = dotted.split(".")
    found: set[Path] = set()
    for root in IMPORT_ROOTS:
        base = root.joinpath(*parts)
        for candidate in (base.with_suffix(".py"), base / "__init__.py"):
            if candidate.is_file():
                found.add(candidate.resolve())
    return found


def imported_files(path: Path) -> set[Path]:
    tree = ast.parse(path.read_text(), filename=str(path))
    found: set[Path] = set()
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # relative import: resolve against the importing file's package
                package = path.parent
                for _ in range(node.level - 1):
                    package = package.parent
                stem = package.relative_to(REPO).parts
                base = ".".join((*stem, node.module)) if node.module else ".".join(stem)
            else:
                base = node.module or ""
            # `from a.b import c` may import module a.b.c or name c from a.b: try both.
            names = [base] + [f"{base}.{alias.name}" for alias in node.names]
        for name in names:
            # Importing a.b.c also runs a/__init__.py and a/b/__init__.py.
            pieces = name.split(".")
            for depth in range(1, len(pieces) + 1):
                found |= module_files(".".join(pieces[:depth])) - {path}
    return found


def reachable(entries: list[Path]) -> Graph:
    graph = Graph()
    todo = list(entries)
    while todo:
        current = todo.pop()
        if current in graph.edges:
            continue
        graph.edges[current] = imported_files(current)
        if any(marker in current.read_text() for marker in DYNAMIC_IMPORT_MARKERS):
            graph.dynamic.add(current)
        todo.extend(graph.edges[current] - graph.edges.keys())
    return graph


def rel(path: Path) -> str:
    return str(path.relative_to(REPO))


def top_folder(path: Path) -> str:
    parts = path.relative_to(CODE_DIR).parts
    return parts[0] if len(parts) > 1 else LOOSE_FILES


def report(entries: list[Path]) -> str:
    graph = reachable(entries)
    live = set(graph.edges)
    every = {p.resolve() for p in CODE_DIR.rglob("*.py") if "__pycache__" not in p.parts}
    dead = sorted(every - live)
    by_top = Counter(top_folder(p) for p in dead)
    live_by_top = Counter(top_folder(p) for p in live if p.is_relative_to(CODE_DIR))
    lines = [
        f"# Live code report ({len(live)} reachable, {len(dead)} unreachable .py files under {CODE_DIR.name}/)",
        "",
        "Entry points: " + ", ".join(f"`{rel(e)}`" for e in entries),
        "Static import graph only: dynamic imports, shell scripts and notebooks are not followed.",
        "",
        "## Per top-level folder (reachable / unreachable)",
        "| folder | reachable | unreachable |",
        "|---|---|---|",
    ]
    for top in sorted(set(by_top) | set(live_by_top)):
        lines.append(f"| `{top}` | {live_by_top[top]} | {by_top[top]} |")
    lines += ["", "## Reachable files (what imports them is in the graph section)"]
    lines += [f"- `{rel(p)}`" for p in sorted(live)]
    lines += ["", "## Files with dynamic imports (check by hand)"]
    lines += [f"- `{rel(p)}`" for p in sorted(graph.dynamic)] or ["- none"]
    lines += ["", "## Unreachable files (candidates for removal, not verdicts)"]
    lines += [f"- `{rel(p)}`" for p in dead]
    lines += ["", "## Import graph of reachable files (importer -> imported)"]
    for source in sorted(graph.edges):
        targets = ", ".join(f"`{rel(t)}`" for t in sorted(graph.edges[source]))
        lines.append(f"- `{rel(source)}` -> {targets or '(no project imports)'}")
    return "\n".join(lines) + "\n"


def main() -> int:
    names = sys.argv[1:]
    if not names or not CODE_DIR.is_dir():
        print(f"{__doc__}\n(code folder: {CODE_DIR})", file=sys.stderr)
        return 2
    entries = [(REPO / name).resolve() for name in names]
    missing = [str(e) for e in entries if not e.is_file()]
    if missing:
        print(f"live_code: entry point(s) not found: {', '.join(missing)} (paths are relative to {REPO})", file=sys.stderr)
        return 2
    print(report(entries), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
