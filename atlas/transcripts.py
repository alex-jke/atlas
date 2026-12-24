"""Token accounting over Claude Code transcripts (read-only).

One API response is logged once per content block, so records are de-duplicated by message id; streaming snapshots of
the same response can carry a partial output count, so the snapshot with the largest output wins.
"""
from __future__ import annotations

import calendar
import json
import re
import time
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Relative weights in units of an input token. They compare tasks with each other and ignore the model; dollars do not.
WRITE_5M, WRITE_1H, READ, OUTPUT = 1.25, 2.0, 0.1, 5.0
CHARS_PER_TOKEN = 4  # rough size of a tool result
SYNTHETIC = "<synthetic>"  # messages Claude Code writes itself (e.g. the usage-limit notice); no API call
TARGET_CHARS = 200
TAIL_BYTES = 400_000


@dataclass(frozen=True)
class Usage:
    input: int = 0
    write_5m: int = 0
    write_1h: int = 0
    read: int = 0
    output: int = 0

    @property
    def context(self) -> int:
        """Tokens the model read for this call."""
        return self.input + self.read + self.write_5m + self.write_1h

    @property
    def weighted(self) -> float:
        return (self.input + WRITE_5M * self.write_5m + WRITE_1H * self.write_1h + READ * self.read
                + OUTPUT * self.output)


@dataclass(frozen=True)
class ToolUse:
    tool_id: str
    name: str
    target: str


@dataclass(frozen=True)
class Call:
    message_id: str
    timestamp: str
    model: str
    usage: Usage
    tools: Tuple[ToolUse, ...] = ()


@dataclass
class Ledger:
    """The API responses of one transcript and the sizes of the tool results that followed them."""
    calls: Dict[str, Call] = field(default_factory=dict)
    result_chars: Dict[str, int] = field(default_factory=dict)

    def real_calls(self) -> List[Call]:
        return [c for c in self.calls.values() if c.model != SYNTHETIC]


@lru_cache(maxsize=1)
def _prices() -> Dict[str, Any]:
    return json.loads((Path(__file__).parent / "prices.json").read_text(encoding="utf-8"))


def cost_usd(model: str, usage: Usage) -> Optional[float]:
    """API list price of one call, None for a model without a price. A comparison, not a bill."""
    name = re.sub(r"(\[.*\]|-\d{8})$", "", model)
    price = _prices()["models"].get(name)
    if price is None:
        return None
    long = _prices()["long_prompt"].get(name)
    if long and usage.context > long["over_tokens"]:
        price = long["price"]
    counts = (usage.input, usage.write_5m, usage.write_1h, usage.read, usage.output)
    return sum(p * n for p, n in zip(price, counts)) / 1_000_000


def epoch(timestamp: str) -> float:
    try:
        return float(calendar.timegm(time.strptime(timestamp[:19], "%Y-%m-%dT%H:%M:%S")))  # transcripts are UTC
    except ValueError:
        return 0.0


def _int(raw: Dict[str, Any], key: str) -> int:
    value = raw.get(key)
    return value if isinstance(value, int) else 0


def _usage(raw: Dict[str, Any]) -> Usage:
    created = raw.get("cache_creation") if isinstance(raw.get("cache_creation"), dict) else {}
    write_1h = _int(created, "ephemeral_1h_input_tokens")
    write_5m = (_int(created, "ephemeral_5m_input_tokens") if "ephemeral_5m_input_tokens" in created
                else _int(raw, "cache_creation_input_tokens") - write_1h)
    return Usage(_int(raw, "input_tokens"), write_5m, write_1h, _int(raw, "cache_read_input_tokens"),
                 _int(raw, "output_tokens"))


def _target(tool_input: Any) -> str:
    if isinstance(tool_input, dict):
        for key in ("file_path", "path", "notebook_path", "command", "description", "pattern", "skill"):
            if isinstance(tool_input.get(key), str) and tool_input[key]:
                return " ".join(tool_input[key].split())[:TARGET_CHARS]
    return ""


def _size(content: Any) -> int:
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(len(part.get("text") or "") for part in content if isinstance(part, dict))
    return 0


def _feed(ledger: Ledger, record: Dict[str, Any]) -> None:
    message = record.get("message")
    if not isinstance(message, dict):
        return
    content = message.get("content")
    blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
    if record.get("type") == "user":
        for block in blocks:
            if block.get("type") == "tool_result" and block.get("tool_use_id"):
                ledger.result_chars[block["tool_use_id"]] = _size(block.get("content"))
        return
    if record.get("type") != "assistant" or not message.get("id") or not isinstance(message.get("usage"), dict):
        return
    usage = _usage(message["usage"])
    tools = tuple(ToolUse(b["id"], b["name"], _target(b.get("input"))) for b in blocks
                  if b.get("type") == "tool_use" and b.get("id") and b.get("name"))
    known = ledger.calls.get(message["id"])
    if known is None:
        ledger.calls[message["id"]] = Call(message["id"], record.get("timestamp") or "", message.get("model") or "?",
                                           usage, tools)
        return
    seen = {t.tool_id for t in known.tools}
    ledger.calls[message["id"]] = replace(
        known, usage=usage if usage.output > known.usage.output else known.usage,
        tools=known.tools + tuple(t for t in tools if t.tool_id not in seen))


def records(path: Path):
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict):
                yield record


def read_ledger(path: Path) -> Ledger:
    ledger = Ledger()
    for record in records(path):
        _feed(ledger, record)
    return ledger


def _tail(path: Path) -> List[Dict[str, Any]]:
    with path.open("rb") as handle:
        handle.seek(max(0, path.stat().st_size - TAIL_BYTES))
        lines = handle.read().decode("utf-8", "replace").splitlines()
    out = []
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            out.append(record)
    return out


def last_context(path: Path) -> Optional[int]:
    """Context size in tokens of the last call."""
    for record in reversed(_tail(path)):
        message = record.get("message")
        if record.get("type") == "assistant" and isinstance(message, dict) and isinstance(message.get("usage"), dict):
            size = _usage(message["usage"]).context
            if size:
                return size
    return None


def last_tools(path: Path, count: int) -> List[str]:
    calls = []
    for record in _tail(path):
        content = (record.get("message") or {}).get("content") if isinstance(record.get("message"), dict) else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                calls.append(f"{block.get('name')}: {_target(block.get('input'))[:110]}")
    return calls[-count:]


def last_work(path: Path, skip: str = "HANDOVER") -> Optional[float]:
    """Time of the last tool call that is not about the handover file (writing it does not make it stale)."""
    stamp = None
    for record in records(path):
        content = (record.get("message") or {}).get("content") if isinstance(record.get("message"), dict) else None
        uses = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_use"] \
            if isinstance(content, list) else []
        if uses and record.get("timestamp") and not all(skip in json.dumps(u.get("input", {})).upper() for u in uses):
            stamp = epoch(record["timestamp"])
    return stamp


def last_model(path: Path) -> Optional[str]:
    model = None
    for record in records(path):
        if record.get("type") == "assistant" and not record.get("isSidechain"):
            found = (record.get("message") or {}).get("model")
            if found and found != SYNTHETIC:
                model = found
    return model
