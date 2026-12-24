"""First-run setup: detect what can be detected, ask only for the rest, write local/config.json. Safe to run again.

One list of questions serves both ways in: the terminal (`atlas setup`) and the `setup` skill, which reads
`atlas setup --questions` and answers with `atlas setup --set key=value ...`.
"""
from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, detect, feedback, guard, notify, schedule, second_model, weekly

HANDOVER = "## State\nAtlas was just set up.\n\n## Timers\nnone\n\n## Open\n"
DESK = ("# Desk: what waits for you\n\nOne row per step only you can do or decide. Strike a row through (~~item~~) when "
        "it is done.\n\n| since | project | item |\n|---|---|---|\n")


def _suggest(found: Dict[str, Any]) -> Dict[str, Any]:
    """Values from detection, used where the config has no answer yet."""
    dirs = found["claude_config_dirs"]
    standard = "~/.claude" if (Path.home() / ".claude").is_dir() else ""  # empty = Claude Code's own default
    return {
        "code_root": (found["code_folders"] or [str(config.main_checkout().parent)])[0],
        "claude.config_dir": dirs[0] if len(dirs) == 1 or os.environ.get("CLAUDE_CONFIG_DIR") and dirs else standard,
        "scheduler": found["scheduler"],
        "notify.method": found["notify"],
        "budget.mode": "auto" if found["plan"] != "none reported" else "none",
        "second_model.preset": next((t for t in ("agy", "ollama") if t in found["tools"]), "custom"),
    }


def _question(key: str, text: str, choices: Optional[List[str]] = None, only_if: str = "") -> Dict[str, Any]:
    return {"key": key, "text": text, "choices": choices or [], "only_if": only_if}


def questions(found: Dict[str, Any]) -> List[Dict[str, Any]]:
    many = len(found["claude_config_dirs"]) > 1
    out = [
        _question("owner", "What should Claude call you? (stays on this machine)"),
        _question("code_root", "In which folder are your projects?", found["code_folders"]),
        *([_question("claude.config_dir", "You have several Claude config folders. Which one runs your project sessions?",
                     found["claude_config_dirs"])] if many else []),
        _question("budget.mode", "How to pace usage? auto = plan limits from the status line, unknown does not block; "
                  "plan = the same, but no sessions are started while the limits are unknown; usd = a weekly amount at "
                  "API list prices; none = no pacing", ["auto", "plan", "usd", "none"]),
        _question("budget.weekly_usd", "Weekly amount in USD", only_if="budget.mode=usd"),
        _question("claude.spawn_model", "Model for sessions Atlas starts (cheaper default; a task can ask for another)",
                  ["sonnet", "opus", "haiku"]),
        _question("notify.method", "How should Atlas notify you?", list(notify.METHODS)),
        _question("notify.command", "Your notification command, with {title} and {message}. It runs without a shell",
                  only_if="notify.method=command"),
    ]
    out += [_question(f"modules.{name}", f"Turn on '{name}'? {text}", ["yes", "no"])
            for name, text in config.MODULES.items()]
    out += [
        _question("second_model.preset", "Which second model?", list(second_model.PRESETS),
                  only_if="modules.second_model=yes"),
        _question("second_model.model", "Model name (empty = the preset's default)", only_if="modules.second_model=yes"),
        _question("second_model.command", "Command (used by the preset 'custom'; {prompt} = argument, else stdin)",
                  only_if="second_model.preset=custom"),
        _question("second_model.data_rule", "What may the second model see?", ["public-only", "all-but-secrets"],
                  only_if="modules.second_model=yes"),
        _question("board.servers", "Names of the shared servers, comma-separated (stay on this machine)",
                  only_if="modules.board=yes"),
        _question("watchdog.auto_clear", "May the watchdog hand over and clear big idle sessions of projects that list 'clear' in "
                  "dispatch_tasks?", ["yes", "no"], only_if="modules.watchdog=yes"),
        _question("weekly_review.weekday", "Weekly review on which day? (0 = Sunday ... 6 = Saturday)",
                  [str(n) for n in range(7)], only_if="modules.weekly_review=yes"),
        _question("weekly_review.hour", "At which hour? (0-23)", only_if="modules.weekly_review=yes"),
        _question("updates.command", "Command that delivers one update, with {file} and {title}",
                  only_if="modules.updates=yes"),
        _question("updates.auto_send", "Send updates without your approval once the review window has passed?",
                  ["yes", "no"], only_if="modules.updates=yes"),
        _question("scheduler", "What runs recurring jobs on this machine?", list(schedule.SCHEDULERS)),
    ]
    return out


def show(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(map(str, value))
    return str(value)


def shown(settings: Dict[str, Any], key: str) -> str:
    """The current value the way it can be typed back in; a command as a JSON list, so that no quoting gets lost."""
    value = current(settings, key)
    return json.dumps(value, ensure_ascii=False) if key.endswith(".command") and value else show(value)


def current(settings: Dict[str, Any], key: str) -> Any:
    node: Any = settings
    for part in key.split("."):
        node = node[part]
    return node


def _applies(settings: Dict[str, Any], condition: str) -> bool:
    if not condition:
        return True
    key, _, wanted = condition.partition("=")
    return show(current(settings, key)) == wanted


def validate(settings: Dict[str, Any]) -> List[str]:
    problems = []
    for key, allowed in (("budget.mode", ("auto", "plan", "usd", "none")), ("notify.method", notify.METHODS),
                         ("scheduler", schedule.SCHEDULERS), ("second_model.preset", tuple(second_model.PRESETS)),
                         ("second_model.data_rule", ("public-only", "all-but-secrets"))):
        if current(settings, key) not in allowed:
            problems.append(f"{key} must be one of {', '.join(allowed)}, not '{current(settings, key)}'")
    if settings["code_root"] and not Path(settings["code_root"]).expanduser().is_dir():
        problems.append(f"code_root {settings['code_root']} is not a folder")
    folder = settings["claude"]["config_dir"]
    if folder and not Path(folder).expanduser().is_dir():
        problems.append(f"claude.config_dir {folder} is not a folder")
    if settings["budget"]["mode"] == "usd" and settings["budget"]["weekly_usd"] <= 0:
        problems.append("budget.mode is usd, so budget.weekly_usd must be above 0")
    review = settings["weekly_review"]
    if not (0 <= review["weekday"] <= 6 and 0 <= review["hour"] <= 23 and 0 <= review["minute"] <= 59):
        problems.append("weekly_review: weekday 0-6, hour 0-23, minute 0-59")
    return problems


def base_settings(found: Dict[str, Any]) -> Dict[str, Any]:
    """The existing configuration, or the defaults with everything detection could fill in."""
    settings = config.load()
    if not config.exists():
        for key, value in _suggest(found).items():
            config.set_value(settings, key, str(value))
    return settings


def _ask(question: Dict[str, Any], default: str) -> str:
    choices = f" ({' / '.join(question['choices'])})" if question["choices"] else ""
    return input(f"{question['text']}{choices} [{default}]: ").strip() or default


def interactive(settings: Dict[str, Any], found: Dict[str, Any]) -> None:
    folder = settings["claude"]["config_dir"]
    if folder and not Path(folder).expanduser().is_dir():  # asked only when there are several, so repair it here
        settings["claude"]["config_dir"] = _suggest(found)["claude.config_dir"]
        print(f"claude.config_dir {folder} is gone; now {settings['claude']['config_dir'] or 'the default of Claude Code'}")
    for question in questions(found):
        if not _applies(settings, question["only_if"]):
            continue
        while True:
            answer = _ask(question, shown(settings, question["key"]))
            trial = copy.deepcopy(settings)  # a refused answer must not become the next default
            try:
                config.set_value(trial, question["key"], answer)
                problems = [p for p in validate(trial) if question["key"].split(".")[-1] in p]
                # the amount is asked right after the mode, so a missing amount is no problem yet
                if not problems or question["key"] == "budget.mode" and answer == "usd":
                    config.set_value(settings, question["key"], answer)
                    break
                print("  " + "; ".join(problems))
            except config.ConfigError as exc:
                print(f"  {exc}")


def finish(settings: Dict[str, Any]) -> None:
    config.save(settings)
    for name in ("kb", "projects", "reports", "state", "tickets"):
        (config.local() / name).mkdir(parents=True, exist_ok=True)
    feedback.record_install()
    weekly.record_enabled(settings["modules"]["weekly_review"])
    for name, text in (("HANDOVER.md", HANDOVER), ("desk.md", DESK)):
        path = config.local() / "reports" / name
        if not path.exists():
            path.write_text(text, encoding="utf-8")


def warnings(settings: Dict[str, Any]) -> List[str]:
    """Settings that are allowed but would fail, or do nothing, at first use."""
    on, second = settings["modules"], settings["second_model"]
    out = []
    if on["updates"] and not settings["updates"]["command"]:
        out.append("updates is on, but updates.command is empty: nothing can be delivered yet")
    if settings["notify"]["method"] == "command" and not settings["notify"]["command"]:
        out.append("notify.method is command, but notify.command is empty: no notification will arrive")
    for group in ("notify", "updates", "second_model"):
        try:
            config.check_command(f"{group}.command", settings[group]["command"])
        except config.ConfigError as exc:
            out.append(f"this setting will not run any more: {exc}")
    if on["second_model"]:
        if second["preset"] == "custom" and not second["command"]:
            out.append("second_model is on, but second_model.command is empty")
        if second["preset"] == "ollama" and not second["command"] and not second["model"]:
            out.append("second_model uses ollama, but second_model.model is empty")
        if on["weekly_review"] and second["data_rule"] == "public-only":
            out.append("the weekly review gets no draft from the second model: its signals quote your prompts, and "
                       "second_model.data_rule is public-only")
    return out


def next_steps(settings: Dict[str, Any]) -> List[str]:
    steps = ["atlas projects            see the git repositories in your projects folder",
             "atlas onboard PATH        preview what Atlas would add to a project (--apply does it)"]
    job_names = {job.module: name for name, job in schedule.jobs().items()}
    for module, job in job_names.items():
        if settings["modules"][module]:
            steps.append(f"atlas schedule activate {job}   start the recurring job")
    if settings["modules"]["away"]:
        steps.append("atlas away install         preview the two hooks away mode needs in your Claude settings (--apply adds them)")
    if settings["notify"]["method"] != "none":
        steps.append('atlas notify "Atlas" "test"   check that a notification arrives')
    return steps


def run(assignments: List[str], accept: bool) -> int:
    found = detect.machine()
    settings = base_settings(found)
    print("Detected: " + ", ".join(f"{k} {v}" for k, v in found.items() if k in ("os", "claude_version", "plan", "scheduler"))
          + f"; tools {', '.join(found['tools'])}")
    if found["login"] == "unknown":
        print("Claude Code is not installed or not logged in, so the plan is unknown: start `claude` once, then run the setup again")
    for assignment in assignments:
        key, sep, value = assignment.partition("=")
        if not sep:
            raise config.ConfigError(f"--set needs key=value, got '{assignment}'")
        config.set_value(settings, key.strip(), value.strip())
    if not assignments and not accept:
        if not sys.stdin.isatty():
            raise config.ConfigError("no terminal to ask in: use --yes (accept what was detected) or --set key=value")
        interactive(settings, found)
    problems = validate(settings)
    if problems:
        raise config.ConfigError("; ".join(problems))
    finish(settings)
    print(f"\nWrote {config.config_path()} (git-ignored)\n  " + "\n  ".join(config.summary(settings)))
    for warning in warnings(settings):
        print(f"  NOTE: {warning}")
    count = guard.refresh_hub()
    print(f"Hub sessions may not edit the files of {count} project(s): deny rules in {config.hub_settings_path()}")
    print("\nNext:\n  " + "\n  ".join(next_steps(settings)))
    return 0
