"""Recurring jobs through what the machine has: launchd (macOS), systemd user timers, or cron.

`write` only creates the files and prints the command that activates them; `activate` runs that command. Nothing is
activated without the user asking for it.
"""
from __future__ import annotations

import os
import platform
import plistlib
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from . import config

SCHEDULERS = ("launchd", "systemd", "cron", "none")
WATCHDOG_MINUTES = 15
WEEKDAYS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")  # 0 = Sunday, as in launchd and cron
PROTECTED_FOLDERS = ("Documents", "Desktop", "Downloads")  # macOS refuses background jobs to read these
LAUNCHER_SOURCE = config.CHECKOUT / "atlas" / "launcher.c"


@dataclass(frozen=True)
class Job:
    name: str
    module: str
    args: List[str]
    every_minutes: int = 0
    weekly: Optional[Dict[str, int]] = None
    keep_alive: bool = False


def jobs() -> Dict[str, Job]:
    weekly = {k: int(config.load()["weekly_review"][k]) for k in ("weekday", "hour", "minute")}
    return {
        "watchdog": Job("watchdog", "watchdog", ["watchdog"], every_minutes=WATCHDOG_MINUTES),
        "weekly-review": Job("weekly-review", "weekly_review", ["weekly", "run"], weekly=weekly),
        "remote-control": Job("remote-control", "remote_control", ["remote-control"], keep_alive=True),
    }


def detect() -> str:
    if platform.system() == "Darwin":
        return "launchd"
    if shutil.which("systemctl") and Path("/run/systemd/system").is_dir():
        return "systemd"
    return "cron" if shutil.which("crontab") else "none"


@dataclass(frozen=True)
class Plan:
    files: Dict[Path, bytes]
    activate: List[List[str]]
    remove: List[List[str]]
    notes: List[str] = field(default_factory=list)
    cron_line: str = ""


def _path_env() -> str:
    """Scheduled jobs start with a minimal PATH; keep the folders of the tools Atlas calls."""
    folders = []
    second = config.load()["second_model"]
    names = [config.load()["claude"]["command"], "git", "gh", "pandoc", "agy", "ollama", *second["command"][:1]]
    for name in names:
        found = shutil.which(name)
        if found and str(Path(found).parent) not in folders:
            folders.append(str(Path(found).parent))
    return ":".join([*folders, *[f for f in ("/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin")
                                 if f not in folders]])


def _log_path(job: Job) -> Path:
    base = Path.home() / "Library" / "Logs" if platform.system() == "Darwin" else config.cache() / "logs"
    return base / f"atlas-{job.name}.log"


def _command(job: Job) -> List[str]:
    return [sys.executable, "-I", str(config.main_checkout() / "bin" / "run_atlas.py"), *job.args]


def _env() -> Dict[str, str]:
    env = {"PATH": _path_env(), "ATLAS_LOCAL": str(config.local())}
    if os.environ.get(config.CACHE_ENV):
        env[config.CACHE_ENV] = os.environ[config.CACHE_ENV]
    return env


def launcher_path() -> Path:
    return Path.home() / ".local" / "share" / "atlas" / "atlas-launcher"


def needs_launcher(folder: Path) -> bool:
    try:
        first = folder.resolve().relative_to(Path.home().resolve()).parts[0]
    except (ValueError, IndexError):
        return False
    return platform.system() == "Darwin" and first in PROTECTED_FOLDERS


def build_launcher() -> Path:
    target = launcher_path()
    if not target.exists() or target.stat().st_mtime < LAUNCHER_SOURCE.stat().st_mtime:
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["cc", "-O2", "-o", str(target), str(LAUNCHER_SOURCE)], check=True)
    return target


def launchd_plan(job: Job) -> Plan:
    label = f"atlas.{job.name}"
    path = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
    command, notes = _command(job), []
    if needs_launcher(config.main_checkout()):
        command = [str(launcher_path()), *command]
        notes.append("Atlas lies in a folder macOS protects, so the job starts through a small compiled launcher. If the "
                     "log says 'Operation not permitted', allow that launcher under Privacy & Security > Full Disk "
                     f"Access: {launcher_path()}")
    data = {"Label": label, "ProgramArguments": command, "EnvironmentVariables": _env(),
            "StandardOutPath": str(_log_path(job)), "StandardErrorPath": str(_log_path(job))}
    if job.every_minutes:
        data["StartInterval"] = job.every_minutes * 60
    if job.weekly:
        data["StartCalendarInterval"] = {"Weekday": job.weekly["weekday"], "Hour": job.weekly["hour"],
                                         "Minute": job.weekly["minute"]}
    if job.keep_alive:
        data.update(RunAtLoad=True, KeepAlive=True)
    domain = f"gui/{os.getuid()}"
    return Plan({path: plistlib.dumps(data)}, [["launchctl", "bootstrap", domain, str(path)]],
                [["launchctl", "bootout", f"{domain}/{label}"]], notes)


def _unit_value(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def systemd_plan(job: Job) -> Plan:
    folder = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd" / "user"
    name = f"atlas-{job.name}"
    environment = "\n".join(f"Environment={_unit_value(f'{k}={v}')}" for k, v in _env().items())
    command = " ".join(_unit_value(part) for part in _command(job))
    service = [f"[Unit]\nDescription=Atlas {job.name}\n", "[Service]",
               "Type=simple" if job.keep_alive else "Type=oneshot", environment, f"ExecStart={command}"]
    if job.keep_alive:
        service += ["Restart=always", "RestartSec=30", "", "[Install]", "WantedBy=default.target"]
    files = {folder / f"{name}.service": ("\n".join(service) + "\n").encode()}
    unit = f"{name}.service"
    if not job.keep_alive:
        when = (f"OnBootSec=5min\nOnUnitActiveSec={job.every_minutes}min" if job.every_minutes else
                f"OnCalendar={WEEKDAYS[job.weekly['weekday']]} *-*-* {job.weekly['hour']:02d}:{job.weekly['minute']:02d}:00"
                "\nPersistent=true")
        files[folder / f"{name}.timer"] = (f"[Unit]\nDescription=Atlas {job.name} timer\n\n[Timer]\n{when}\n\n"
                                           "[Install]\nWantedBy=timers.target\n").encode()
        unit = f"{name}.timer"
    return Plan(files, [["systemctl", "--user", "daemon-reload"], ["systemctl", "--user", "enable", "--now", unit]],
                [["systemctl", "--user", "disable", "--now", unit]],
                ["User timers stop when you log out unless lingering is on: loginctl enable-linger"])


def cron_plan(job: Job) -> Plan:
    if job.every_minutes:
        when = f"*/{job.every_minutes} * * * *"
    elif job.weekly:
        when = f"{job.weekly['minute']} {job.weekly['hour']} * * {job.weekly['weekday']}"
    else:
        when = "@reboot"
    environment = " ".join(f"{k}={shlex.quote(v)}" for k, v in _env().items())
    command = " ".join(shlex.quote(part) for part in _command(job))
    line = f"{when} env {environment} {command} >> {shlex.quote(str(_log_path(job)))} 2>&1 # atlas:{job.name}"
    notes = ["cron starts it at boot only; it does not restart a session that ends"] if job.keep_alive else []
    return Plan({}, [], [], notes, cron_line=line.replace("%", "\\%"))


def plan(job_name: str, scheduler: str = "") -> Plan:
    known = jobs()
    if job_name not in known:
        raise config.ConfigError(f"unknown job '{job_name}' (one of {', '.join(known)})")
    config.require(known[job_name].module)
    scheduler = scheduler or config.load()["scheduler"]
    builders = {"launchd": launchd_plan, "systemd": systemd_plan, "cron": cron_plan}
    if scheduler not in builders:
        raise config.ConfigError("no scheduler configured; set scheduler=launchd, systemd or cron, or run the command "
                                 f"yourself: atlas {' '.join(known[job_name].args)}")
    return builders[scheduler](known[job_name])


def write(job_name: str) -> Plan:
    found = plan(job_name)
    _log_path(jobs()[job_name]).parent.mkdir(parents=True, exist_ok=True)
    if any(path.suffix == ".plist" for path in found.files) and needs_launcher(config.main_checkout()):
        build_launcher()
    for path, content in found.files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        print(f"wrote {path}")
    for note in found.notes:
        print("note: " + note)
    return found


def _crontab_without(job_name: str) -> List[str]:
    current = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    return [line for line in current.stdout.splitlines() if not line.endswith(f"# atlas:{job_name}")]


def _write_crontab(lines: List[str]) -> None:
    subprocess.run(["crontab", "-"], input="\n".join(lines) + "\n", text=True, check=True)


def activate(job_name: str) -> None:
    found = write(job_name)
    if found.cron_line:
        _write_crontab([*_crontab_without(job_name), found.cron_line])
    if config.load()["scheduler"] == "launchd":  # replace a loaded older version; fails harmlessly when none is loaded
        subprocess.run(found.remove[0], capture_output=True)
    for command in found.activate:
        subprocess.run(command, check=True)
    print(f"active: {job_name}. Its log: {_log_path(jobs()[job_name])}")


def remove(job_name: str) -> None:
    found = plan(job_name)
    if found.cron_line:
        _write_crontab(_crontab_without(job_name))
    for command in found.remove:
        subprocess.run(command, capture_output=True)
    for path in found.files:
        path.unlink(missing_ok=True)
    print(f"removed: {job_name}")
