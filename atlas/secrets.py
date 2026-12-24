"""What must never travel: token-like strings and secret-looking files. Used by notices, mail, the second model, pages."""
from __future__ import annotations

import re

TOKEN = re.compile(
    r"sk-ant-[A-Za-z0-9_-]{8}|sk-[A-Za-z0-9]{24}|gh[pousr]_[A-Za-z0-9]{16}|github_pat_|glpat-|xox[abprs]-|"
    r"AKIA[0-9A-Z]{12}|AIza[0-9A-Za-z_-]{30}|hf_[A-Za-z0-9]{24}|-----BEGIN [A-Z ]*PRIVATE KEY|"
    r"\b(?:password|passwd|api[_-]?key|secret[_-]?key)\s*[:=]\s*['\"]?[^\s'\"<{$]{6}", re.IGNORECASE)
# Case-insensitive: some file systems serve .ENV as .env. Secret-named folders count anywhere in the path.
FILE = re.compile(
    r"(^|/)(\.env(\..*)?|\.netrc|\.pgpass|settings\.local\.json|local\.ya?ml|config\.ya?ml|id_(rsa|ed25519|ecdsa)|"
    r"[^/]*\.(pem|key|p12|pfx|kdbx))$|(^|/)(credentials|oauth|secrets?|\.ssh|\.gnupg|\.aws)[^/]*(/|$)", re.IGNORECASE)


def has_token(text: str) -> bool:
    return TOKEN.search(text) is not None


def is_secret_file(path: str) -> bool:
    return FILE.search(path) is not None
