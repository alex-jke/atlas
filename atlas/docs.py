"""Markdown files with a small `key: value` header: kb entries, project entries, messages, tickets (docs/FORMAT.md)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Union

KINDS = {"machine", "device", "account", "tool", "constraint", "lesson", "practice"}
OWNED_KINDS = {"machine", "device", "account"}
SCOPES = {"public", "private"}
PRACTICE_STATUSES = {"proposed", "trial", "adopted", "retired"}
TIERS = {"S", "M", "L"}
CONFIDENCES = {"tested", "reported", "untested"}
MESSAGE_TYPES = {"fact", "lesson", "harness-result", "question", "answer", "task", "proposal", "human-step"}
PROJECT_STATUSES = {"active", "paused", "done"}
DISPATCH_LEVELS = {"never", "ask", "allowed"}
YES_NO = {"yes", "no"}

REQUIRED_ENTRY = ("id", "kind", "title", "scope", "verified", "source")
REQUIRED_PROJECT = ("id", "kind", "title", "path", "tier", "status", "accepts", "dispatch", "onboarded", "verified")
REQUIRED_MESSAGE = ("from", "to", "type", "title", "scope", "date")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ID = re.compile(r"^[a-z0-9]+(?:[.-][a-z0-9]+)*$")
FRONT = "---"

Value = Union[str, List[str]]


class FormatError(ValueError):
    """A file does not follow docs/FORMAT.md."""


@dataclass(frozen=True)
class Doc:
    path: Path
    meta: Dict[str, Value]
    body: str

    def get(self, key: str) -> str:
        value = self.meta.get(key, "")
        if isinstance(value, list):
            raise FormatError(f"{self.path}: '{key}' must be a single value")
        return value

    def get_list(self, key: str) -> List[str]:
        value = self.meta.get(key, [])
        return value if isinstance(value, list) else [value]


def _unquote(raw: str) -> str:
    raw = raw.strip()
    return raw[1:-1] if len(raw) >= 2 and raw[0] == raw[-1] == '"' else raw


def _value(raw: str) -> Value:
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        return [_unquote(item) for item in inner.split(",")] if inner else []
    return _unquote(raw)


def parse(text: str, path: Path) -> Doc:
    lines = text.splitlines()
    if not lines or lines[0].strip() != FRONT:
        raise FormatError(f"{path}: missing '---' header")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == FRONT)
    except StopIteration:
        raise FormatError(f"{path}: header is not closed with '---'") from None
    meta: Dict[str, Value] = {}
    for number, line in enumerate(lines[1:end], start=2):
        if not line.strip():
            continue
        key, sep, raw = line.partition(":")
        if not sep or not key.strip() or key != key.strip():
            raise FormatError(f"{path}:{number}: expected 'key: value', got {line!r}")
        if key in meta:
            raise FormatError(f"{path}:{number}: duplicate key '{key}'")
        meta[key] = _value(raw)
    return Doc(path, meta, "\n".join(lines[end + 1:]).strip())


def read(path: Path) -> Doc:
    return parse(path.read_text(encoding="utf-8"), path)


def header(fields: Dict[str, Value]) -> str:
    """The header block for a new file. Line breaks in a value would break the format, so they become spaces."""
    lines = [FRONT]
    for key, value in fields.items():
        if isinstance(value, list):
            lines.append(f"{key}: [{', '.join(value)}]")
        else:
            text = " ".join(str(value).split())
            quote = text.startswith("[") or (len(text) >= 2 and text[0] == text[-1] == '"')
            lines.append(f'{key}: "{text}"' if quote else f"{key}: {text}")
    return "\n".join([*lines, FRONT]) + "\n"


def _enum(doc: Doc, key: str, allowed: set, errors: List[str]) -> None:
    if key in doc.meta and doc.get(key) not in allowed:
        errors.append(f"{doc.path}: {key} '{doc.get(key)}' not in {sorted(allowed)}")


def _required(doc: Doc, required: tuple, errors: List[str]) -> None:
    missing = [key for key in required if not doc.meta.get(key)]
    if missing:
        errors.append(f"{doc.path}: missing {', '.join(missing)}")


def validate_entry(doc: Doc) -> List[str]:
    errors: List[str] = []
    _required(doc, REQUIRED_ENTRY, errors)
    if doc.meta.get("id") and not ID.match(doc.get("id")):
        errors.append(f"{doc.path}: id '{doc.get('id')}' must be lowercase words joined by '.' or '-'")
    _enum(doc, "kind", KINDS, errors)
    _enum(doc, "scope", SCOPES, errors)
    _enum(doc, "confidence", CONFIDENCES, errors)
    _enum(doc, "conflict", YES_NO, errors)
    verified = doc.get("verified")
    if verified and verified != "unverified" and not DATE.match(verified):
        errors.append(f"{doc.path}: verified must be YYYY-MM-DD or 'unverified'")
    kind = doc.get("kind")
    if kind in OWNED_KINDS and not doc.meta.get("owner"):
        errors.append(f"{doc.path}: a {kind} needs an owner")
    if kind == "practice":
        _required(doc, ("status", "tiers"), errors)
        _enum(doc, "status", PRACTICE_STATUSES, errors)
        bad = set(doc.get_list("tiers")) - TIERS
        if bad:
            errors.append(f"{doc.path}: unknown tiers {sorted(bad)}")
    if "detect" in doc.meta:
        try:
            re.compile(doc.get("detect"))
        except re.error as exc:
            errors.append(f"{doc.path}: detect is not a valid regex ({exc})")
    return errors


def validate_project(doc: Doc, folder: Path) -> List[str]:
    errors: List[str] = []
    _required(doc, REQUIRED_PROJECT, errors)
    if doc.meta.get("id") and not ID.match(doc.get("id")):
        errors.append(f"{doc.path}: id '{doc.get('id')}' must be lowercase words joined by '.' or '-'")
    if doc.meta.get("kind") and doc.get("kind") != "project":
        errors.append(f"{doc.path}: kind must be 'project'")
    for key, allowed in (("tier", TIERS), ("status", PROJECT_STATUSES), ("accepts", SCOPES),
                         ("dispatch", DISPATCH_LEVELS), ("onboarded", YES_NO)):
        _enum(doc, key, allowed, errors)
    if doc.meta.get("path") and not folder.is_dir():
        errors.append(f"{doc.path}: path {folder} does not exist")
    return errors


def validate_message(doc: Doc) -> List[str]:
    errors: List[str] = []
    _required(doc, REQUIRED_MESSAGE, errors)
    _enum(doc, "type", MESSAGE_TYPES, errors)
    _enum(doc, "scope", SCOPES, errors)
    if doc.meta.get("date") and not DATE.match(doc.get("date")):
        errors.append(f"{doc.path}: date must be YYYY-MM-DD")
    return errors
