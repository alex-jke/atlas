"""One notification to the user: desktop, ntfy (phone) or your own command. No secrets are stored in the config."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import urllib.request
from typing import List, Tuple

from . import config, secrets

METHODS = ("none", "desktop", "ntfy", "command")
TIMEOUT_S = 20


def _desktop(title: str, message: str) -> List[str]:
    if platform.system() == "Darwin":
        # Arguments, not text inside the script: a quote in a session name must not become AppleScript.
        script = "on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run"
        return ["osascript", "-e", script, "--", title, message]  # after --, a title "-e" is no option
    if shutil.which("notify-send"):
        return ["notify-send", "--app-name=Atlas", "--", title, message]
    raise RuntimeError("no desktop notifier found (install notify-send, or use notify.method=ntfy or command)")


def _ntfy(settings: dict, title: str, message: str) -> None:
    topic = os.environ.get(settings["ntfy_topic_env"]) or _topic_file()
    if not topic:
        raise RuntimeError(f"no ntfy topic: set {settings['ntfy_topic_env']} or write it to {_topic_path()}")
    request = urllib.request.Request(f"{settings['ntfy_server'].rstrip('/')}/{topic}", data=message.encode("utf-8"),
                                     headers={"Title": title.encode("ascii", "replace").decode()})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S):
        pass


def _topic_path():
    return config.local() / "ntfy-topic"


def _topic_file() -> str:
    """Scheduled jobs do not see your shell's environment, so the topic may live in local/ntfy-topic (git-ignored)."""
    return _topic_path().read_text(encoding="utf-8").strip() if _topic_path().exists() else ""


def push(title: str, message: str) -> Tuple[bool, str]:
    settings = config.load()["notify"]
    if secrets.has_token(title + "\n" + message):
        return False, "refused: the text looks like it contains a secret"
    try:
        if settings["method"] == "none":
            return False, "notifications are off (notify.method)"
        if settings["method"] == "ntfy":
            _ntfy(settings, title, message)
            return True, "sent"
        if settings["method"] == "command":
            if not settings["command"]:
                return False, "notify.command is empty"
            command = config.fill_command("notify.command", settings["command"], {"title": title, "message": message})
        else:
            command = _desktop(title, message)
        result = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT_S)
        return result.returncode == 0, (result.stderr.strip() or "sent")[-200:]
    except (OSError, RuntimeError, config.ConfigError, subprocess.SubprocessError) as exc:
        return False, str(exc)[-200:]
