"""Local overview page: sessions, budget, board, inboxes, desk, tickets. Built on every load, zero tokens.

Served on 127.0.0.1 only. It can show files of registered projects; secret-looking files are refused.
"""
from __future__ import annotations

import datetime
import html
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, quote, urlparse

from . import board, config, core, secrets, sessions, tickets, transcripts, usage

HUNG_MIN, WAIT_MIN = 30, 5
MAX_FILE_BYTES = 300_000
CSS = """body{font:14px system-ui,sans-serif;max-width:1000px;margin:2em auto;padding:0 1em;color:#222;background:#fff}
h2{border-bottom:1px solid #ddd;margin-top:1.6em}table{border-collapse:collapse;display:block;overflow-x:auto}
td,th{padding:3px 12px 3px 0;border-bottom:1px solid #eee;text-align:left}summary{cursor:pointer}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%}.running{background:#2a9d4b}
.waiting{background:#e0a100}.hung{background:#d33}.dead{background:#aaa}.idle{background:#7aa7d6}
.err{color:#b00}.small{color:#666;font-size:12px}code{font-size:12px}
@media(prefers-color-scheme:dark){body{background:#161a19;color:#ddd}h2,td,th{border-color:#333}.err{color:#f77}
a{color:#8cc}.small{color:#999}}"""


def e(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def classify(session: Dict[str, Any], alive: bool, idle_min: Optional[float]) -> str:
    if not alive:
        return "dead"
    if session.get("state") == "blocked" and (idle_min is None or idle_min > WAIT_MIN):
        return "waiting"
    if session.get("status") in ("busy", "working") or session.get("state") == "working":
        return "hung" if idle_min is not None and idle_min > HUNG_MIN else "running"
    return "idle"


def safe_path(raw: str, roots: List[Path]) -> Optional[Path]:
    """The file if it lies inside one of the roots (after resolving links) and does not look secret."""
    try:
        path = Path(raw).expanduser().resolve()
    except (OSError, RuntimeError):
        return None
    if secrets.is_secret_file(str(path)) or not path.is_file():
        return None
    return path if any(root.resolve() in path.parents for root in roots) else None


def desk_counts(text: str, today: datetime.date) -> Tuple[int, int]:
    """(open rows, open rows older than 7 days); struck-through rows are closed."""
    open_rows = old = 0
    for line in text.splitlines():
        match = re.match(r"\| (\d{4}-\d{2}-\d{2}) \|", line)
        if match and "~~" not in line:
            open_rows += 1
            old += (today - datetime.date.fromisoformat(match[1])).days > 7
    return open_rows, old


def _table(head: List[str], rows: List[List[str]]) -> str:
    if not rows:
        return "<p>none</p>"
    return ("<table><tr>" + "".join(f"<th>{e(h)}" for h in head) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows) + "</table>")


def _file_link(path: Path, label: str) -> str:
    return f"<a href='/file?p={quote(str(path))}'>{e(label)}</a>"


def sessions_block() -> str:
    projects, out = core.project_paths(with_hub=True), []
    for s in sessions.listing():
        found = sessions.facts(s)
        kind = classify(s, found["alive"], found["idle_min"])
        idle = f"{found['idle_min']:.0f} min" if found["idle_min"] is not None else "?"
        calls = transcripts.last_tools(found["transcript"], 10) if found["transcript"] else []
        body = "<ol>" + "".join(f"<li><code>{e(c)}</code></li>" for c in calls) + "</ol>"
        out.append((sessions.project_of(s.get("cwd", ""), projects),
                    f"<details><summary><span class='dot {kind}'></span> <b>{e(s.get('name') or '?')}</b> "
                    f"<code>{e(s.get('id') or 'interactive')}</code> {kind} · ctx {found['ctx'] or '?'}k · idle {idle}"
                    f"</summary>{body}</details>"))
    return "<h2>Sessions</h2>" + ("".join(f"<div>{e(pid)} {text}</div>" for pid, text in sorted(out)) or "<p>none</p>")


def budget_block() -> str:
    found = usage.budget()
    return f"<h2>Budget</h2><p><b>{e(found.verdict)}</b></p>" + "".join(f"<p>{e(line)}</p>" for line in found.lines)


def board_block() -> str:
    if not config.enabled("board"):
        return ""
    return "<h2>Board</h2>" + _table(["server", "gpus", "project", "until", "purpose"], [
        [e(c["server"]), e(c["gpus"]), e(c["project"]), e(board.when(c["until"])), e(c["purpose"])]
        for c in board.active()])


def mail_block() -> str:
    rows = [[e(pid), str(len(core.open_messages(pid, path))),
             str(len(core.markdown_files(path / core.MAIL_FOLDER / "outbox")))]
            for pid, path in sorted(core.project_paths().items())]
    return "<h2>Mail</h2>" + _table(["project", "open in inbox", "outbox"], rows)


def desk_block() -> str:
    path = core.reports_dir() / "desk.md"
    if not path.exists():
        return ""
    open_rows, old = desk_counts(path.read_text(encoding="utf-8"), datetime.date.today())
    return (f"<h2>Desk</h2><p>{open_rows} open, {old} older than 7 days (a newer record may have closed them). "
            f"{_file_link(path, 'desk.md')}</p>")


def tickets_block() -> str:
    rows = [[_file_link(t.path, t.get("id")), e(t.get("status")), e(t.get("priority")), e(t.get("owner")),
             e(t.get("title"))] for t in tickets.load() if t.get("status") not in tickets.CLOSED]
    return "<h2>Tickets</h2>" + _table(["id", "status", "priority", "owner", "title"], rows)


BLOCKS: Tuple[Callable[[], str], ...] = (budget_block, sessions_block, board_block, mail_block, desk_block, tickets_block)


def page() -> str:
    parts = []
    for block in BLOCKS:
        try:
            parts.append(block())
        except Exception as exc:  # noqa: BLE001 - one broken source must not hide the others; the page says so
            parts.append(f"<p class=err>{e(block.__name__)}: {e(type(exc).__name__)}: {e(exc)}</p>")
    legend = " ".join(f"<span class='dot {c}'></span> {c}" for c in ("running", "waiting", "hung", "idle", "dead"))
    return (f"<!DOCTYPE html><html lang=en><meta charset=utf-8><title>Atlas overview</title><style>{CSS}</style>"
            f"<h1>Atlas overview</h1><p class=small>{legend} · built {time.strftime('%H:%M:%S')}, reload to refresh</p>"
            + "".join(parts))


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: str) -> None:
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802 - name given by the base class
        # Only this machine's own names: a web page must not reach the server through a DNS name that points here.
        if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
            return self._send(403, "refused")
        url = urlparse(self.path)
        if url.path == "/":
            return self._send(200, page())
        if url.path == "/file":
            roots = [*core.project_paths().values(), core.reports_dir(), tickets.folder()]
            path = safe_path(parse_qs(url.query).get("p", [""])[0], roots)
            if path is None:
                return self._send(403, "refused: outside the projects, missing, or secret-looking")
            text = path.read_bytes()[:MAX_FILE_BYTES].decode("utf-8", "replace")
            return self._send(200, f"<!DOCTYPE html><meta charset=utf-8><style>{CSS}</style><p>{e(path)}</p><pre>{e(text)}</pre>")
        return self._send(404, "not found")

    def log_message(self, *_args: Any) -> None:
        pass


def serve(port: int) -> None:
    config.require("overview")
    print(f"http://127.0.0.1:{port}/  (Ctrl-C to stop)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
