"""One job for a second model (another vendor or a local one); the answer goes to a file and costs no Claude tokens.

    atlas ask OUT.md PROMPT.md [FILE ...]

Files are appended to the prompt. Secret-looking files and token-like strings are refused, not filtered. The model gets
text only and runs in an empty folder. Treat the answer like a subagent's report: check its claims against the source.
"""
from __future__ import annotations

import subprocess
import tempfile
import time
from pathlib import Path
from typing import List, Sequence, Tuple

from . import config, core, secrets

PRESETS = {
    # {prompt} in the command: passed as an argument; without it the prompt goes to stdin.
    "agy": (["agy", "-p", "{prompt}", "--model", "{model}", "--mode", "plan", "--output-format", "text"],
            "gemini-4-neon-high"),
    "ollama": (["ollama", "run", "{model}"], ""),
    "custom": ([], ""),
}
NO_TOOLS = ("You have no tools and no shell: do not run commands or open files. Everything you need is in this "
            "message; answer directly in text.\n\n")
TIMEOUT_S = 1800
MAX_ARGUMENT_BYTES = 120_000  # Linux refuses a single argument above 128 KiB


class Refused(ValueError):
    """The job was not sent."""


def command() -> Tuple[List[str], str]:
    settings = config.load()["second_model"]
    if settings["preset"] not in PRESETS:
        raise config.ConfigError(f"second_model.preset must be one of {', '.join(PRESETS)}")
    argv, model = PRESETS[settings["preset"]]
    argv, model = settings["command"] or argv, settings["model"] or model
    if not argv or ("{model}" in argv and not model):
        raise config.ConfigError("second_model needs a " + ("model" if argv else "command"))
    return argv, model


def _check_scope(file: Path) -> None:
    """data_rule public-only: nothing from projects that accept private messages, nothing from local/."""
    if config.load()["second_model"]["data_rule"] != "public-only":
        return
    private = [config.local()] + [core.project_dir(p) for p in core.load_projects().values()
                                  if p.get("accepts") == "private"]
    for folder in private:
        if folder.resolve() in [file.resolve(), *file.resolve().parents]:
            raise Refused(f"{file} is private (data_rule public-only). Allow it for everything but secrets with: "
                          "atlas setup --set second_model.data_rule=all-but-secrets")


def build_prompt(prompt: Path, files: Sequence[Path]) -> str:
    if not prompt.is_file():
        raise Refused(f"PROMPT must be a file with the instructions; there is no file '{prompt}'. Write the prompt into a file "
                      "first: atlas ask OUT.md PROMPT.md [FILE ...]")
    parts = [NO_TOOLS + prompt.read_text(encoding="utf-8")]
    for file in files:
        if secrets.is_secret_file(str(file.resolve())):
            raise Refused(f"{file} looks like a secret file")
        _check_scope(file)
        parts.append(f"===== {file.name}\n{file.read_text(encoding='utf-8', errors='replace')}")
    body = "\n\n".join(parts)
    if secrets.has_token(body):
        raise Refused("the prompt contains something that looks like a token, key or password")
    return body


def ask(out: Path, prompt: Path, files: Sequence[Path]) -> str:
    config.require("second_model")
    argv, model = command()
    body = build_prompt(prompt, files)
    as_argument = "{prompt}" in argv
    if as_argument and len(body.encode("utf-8")) > MAX_ARGUMENT_BYTES:
        raise Refused(f"the prompt has {len(body.encode('utf-8')) // 1000} kB, this command takes at most "
                      f"{MAX_ARGUMENT_BYTES // 1000} kB as an argument: send fewer files")
    argv = config.fill_command("second_model.command", argv, {"model": model, "prompt": body})
    started = time.time()
    with tempfile.TemporaryDirectory() as empty:
        result = subprocess.run(argv, cwd=empty,
                                input=None if as_argument else body, stdin=subprocess.DEVNULL if as_argument else None,
                                capture_output=True, text=True, timeout=TIMEOUT_S)
    if result.returncode != 0 or not result.stdout.strip():
        raise RuntimeError(f"{argv[0]} gave no answer (exit {result.returncode}): {result.stderr.strip()[-400:]}")
    out.write_text(result.stdout, encoding="utf-8")
    log = config.cache() / "second-model-log.csv"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a") as handle:
        handle.write(f"{int(started)},{time.time() - started:.0f},{model},{len(body)},{len(result.stdout)}\n")
    return f"{out} ({len(result.stdout.splitlines())} lines, {time.time() - started:.0f} s, {model or argv[0]})"
