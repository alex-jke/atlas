"""Markdown files to one static tabbed HTML page. Rendered with pandoc at build time, so it loads nothing from outside.

With `notes`, every `## ` section gets a note box, and numbered items on a tab with the id `decisions` get
Do it / Not now / Discuss buttons. The notes are saved only when the page is published as a Claude artifact with the
capabilities {"db": {}, "comments": {"composer_only": true}}; elsewhere they stay in the reader's browser.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import List

ASSETS = Path(__file__).parent / "assets"


def _render(path: str) -> str:
    if not path:
        return ""
    return subprocess.run(["pandoc", "-f", "gfm", "-t", "html5", path], capture_output=True, text=True, check=True).stdout


def build(out: Path, title: str, tabs: List[str], notes: bool = False) -> int:
    if not shutil.which("pandoc"):
        raise RuntimeError("`atlas page` needs pandoc (https://pandoc.org)")
    parsed = []
    for spec in tabs:
        parts = spec.split(":")
        if len(parts) not in (3, 4) or not re.fullmatch(r"[a-z0-9-]+", parts[0]):
            raise ValueError(f"'{spec}' is not id:Label:file.md[:check.md] (id: lowercase letters, digits, '-')")
        parsed.append((parts[0], parts[1], _render(parts[2]), _render(parts[3] if len(parts) == 4 else "")))
    nav = "".join(f'<a href="#{i}" data-t="{i}">{html.escape(label)}</a>' for i, label, _, _ in parsed)
    sections = "".join(f'<section id="v-{i}" class="tab">' + (f'<div class="check">{check}</div>' if check else "")
                       + f"<article>{body}</article></section>" for i, _, body, check in parsed)
    values = {"@@TITLE@@": html.escape(title), "@@NAV@@": nav, "@@IDS@@": ",".join(json.dumps(i) for i, *_ in parsed),
              "@@NOTES_CSS@@": (ASSETS / "notes.css").read_text() if notes else "",
              "@@NOTES_SCRIPT@@": f"<script>{(ASSETS / 'notes.js').read_text()}</script>" if notes else "",
              "@@SECTIONS@@": sections}  # last, so text in a document is never read as a placeholder
    page = (ASSETS / "page.html").read_text(encoding="utf-8")
    for key, value in values.items():
        page = page.replace(key, value)
    out.write_text(page, encoding="utf-8")
    return len(page)
