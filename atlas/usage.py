"""What your Claude sessions use, per project, and whether the weekly budget lasts until its reset.

Readings of the plan limits come from the status line (hooks/statusline.py logs them); token counts come from the local
transcripts. Plans without limits in the status line (API billing) can pace a weekly dollar amount instead.
"""
from __future__ import annotations

import csv
import datetime
import json
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import config, core
from . import transcripts as ts

HISTORY_FIELDS = ["t", "five_pct", "five_reset", "week_pct", "week_reset", "account", "session", "project"]
DAY = 86400
WEEK = 7 * DAY
SAME_WINDOW_S = 3600  # reset times of one window can differ by seconds between readings
SLACK_POINTS = 5  # allowed lead over an even pace
STOP_POINTS = 90
FIVE_HOUR_WARN_POINTS = 80
BURN_MIN_HOURS = 3  # a shorter span is too noisy to project
FIRST_WORD = re.compile(r"[\w./-]+")
# `cd X &&`, `VAR=value;` and similar prefixes hide what a Bash command does.
LEADING_NOISE = re.compile(r"^(?:\s*(?:cd\s+\S+|[A-Za-z_]\w*=\S*|export\s+\S+)\s*(?:&&|;|\n)?\s*)+")


# ---------------------------------------------------------------- plan readings

@dataclass(frozen=True)
class Reading:
    time: float
    five_pct: Optional[float]
    five_reset: Optional[float]
    week_pct: Optional[float]
    week_reset: Optional[float]


def history_path() -> Path:
    return config.cache() / "usage" / "usage-history.csv"


def account() -> str:
    """The plan account: the name of the Claude config folder (people with two accounts keep two folders)."""
    return config.claude_config_dir().name


def _number(cell: str) -> Optional[float]:
    try:
        return float(cell)
    except (TypeError, ValueError):
        return None


def readings(name: str = "") -> List[Reading]:
    path, name = history_path(), name or account()
    if not path.exists():
        return []
    with path.open(newline="") as handle:
        return [Reading(float(r["t"]), _number(r["five_pct"]), _number(r["five_reset"]), _number(r["week_pct"]),
                        _number(r["week_reset"]))
                for r in csv.DictReader(handle) if r.get("account") == name and _number(r["t"]) is not None]


@dataclass(frozen=True)
class Budget:
    """ok: True = go, False = the budget would not last, None = nothing is known."""
    ok: Optional[bool]
    verdict: str
    lines: Tuple[str, ...] = ()


def _clock(moment: float) -> str:
    return datetime.datetime.fromtimestamp(moment).strftime("%a %Y-%m-%d %H:%M")


def pace(used: float, reset: float, now: float) -> Tuple[float, float]:
    """(used % minus elapsed % of the week, time at which 100 % is reached at the average rate so far)."""
    elapsed = max(now - (reset - WEEK), 1)
    empty = (reset - WEEK) + elapsed * 100 / used if used > 0 else float("inf")
    return used - 100 * elapsed / WEEK, empty


def plan_budget(rows: List[Reading], now: float) -> Budget:
    weekly = [r for r in rows if r.week_pct is not None and r.week_reset is not None]
    if not weekly:
        return Budget(None, "UNKNOWN: no plan reading yet (the status line logs one after the next reply)")
    reset = max(r.week_reset for r in weekly)
    if reset <= now:
        return Budget(None, f"UNKNOWN: the week was reset at {_clock(reset)}, no reading since")
    # Usage only grows within a window; an idle session reports an older, lower value, so the maximum counts.
    window = [r for r in weekly if abs(r.week_reset - reset) < SAME_WINDOW_S]
    used = max(r.week_pct for r in window)
    over, empty = pace(used, reset, now)
    lines = [f"week: {used:.0f} % used, {over:+.0f} points vs an even pace, resets {_clock(reset)}"]
    if empty < reset:
        lines.append(f"at the average rate of this week it is empty {_clock(empty)}")
    recent = [r for r in window if r.time >= now - DAY]
    burn_out = None
    if len(recent) >= 2:
        hours = (recent[-1].time - recent[0].time) / 3600
        burned = max(r.week_pct for r in recent) - recent[0].week_pct
        if hours >= BURN_MIN_HOURS and burned > 0:
            at = now + (100 - used) / (burned / hours) * 3600
            lines.append(f"last 24 h: {burned / hours * 24:.0f} points per day → "
                         + (f"empty {_clock(at)}" if at < reset else "lasts until the reset"))
            burn_out = at if at < reset else None
    five = [r for r in rows if r.five_pct is not None and r.five_reset is not None and r.five_reset > now]
    five_used = 0.0
    if five:
        latest_reset = max(r.five_reset for r in five)
        five_used = max(r.five_pct for r in five if abs(r.five_reset - latest_reset) < SAME_WINDOW_S)
        lines.append(f"5 h window: {five_used:.0f} % used, resets {_clock(latest_reset)}")
    if used >= STOP_POINTS:
        verdict, ok = "STOP: the week is nearly used up. Finish the current step, hand over, ask before more work", False
    elif over > SLACK_POINTS or burn_out:
        verdict, ok = "OVER PACE: lean mode (no optional subagents, cheaper models, defer nice-to-haves)", False
    elif five_used >= FIVE_HOUR_WARN_POINTS:
        verdict, ok = "5 H WINDOW NEARLY FULL: only cheap work until it resets", False
    else:
        verdict, ok = f"OK: {SLACK_POINTS - over:.0f} points of headroom", True
    return Budget(ok, verdict, tuple(lines))


def usd_budget(limit: float, now: float) -> Budget:
    """A week from Monday 00:00 local time, paced like a plan week."""
    today = datetime.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    start = (today - datetime.timedelta(days=today.weekday())).timestamp()
    spent = sum(b.usd for b in build(core.project_paths(with_hub=True), start).by_project.values())
    if limit <= 0:
        return Budget(None, "UNKNOWN: set budget.weekly_usd")
    over, _ = pace(100 * spent / limit, start + WEEK, now)
    line = f"since Monday: {spent:.2f} of {limit:.2f} USD (API list price), {over:+.0f} points vs an even pace"
    if spent >= limit * STOP_POINTS / 100:
        return Budget(False, "STOP: the weekly amount is nearly used up", (line,))
    if over > SLACK_POINTS:
        return Budget(False, "OVER PACE: lean mode", (line,))
    return Budget(True, "OK", (line,))


def budget(now: float = 0.0) -> Budget:
    now = now or time.time()
    settings = config.load()["budget"]
    if settings["mode"] == "none":
        return Budget(True, "OK: budget checks are off")
    if settings["mode"] == "usd":
        return usd_budget(float(settings["weekly_usd"]), now)
    return plan_budget(readings(), now)


def may_spend(found: Budget) -> bool:
    """Unknown does not block in auto mode (the plan may have no limits); `plan` insists on a reading."""
    return found.ok if found.ok is not None else config.load()["budget"]["mode"] == "auto"


# ---------------------------------------------------------------- transcripts

def encode(path: Path) -> str:
    """Claude Code's folder name for a project path."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


@dataclass
class Bucket:
    weighted: float = 0.0
    usd: float = 0.0
    calls: int = 0


@dataclass
class Report:
    since: float
    by_project: Dict[str, Bucket] = field(default_factory=lambda: defaultdict(Bucket))
    by_agent: Dict[Tuple[str, str], Bucket] = field(default_factory=lambda: defaultdict(Bucket))
    by_model: Dict[Tuple[str, str], Bucket] = field(default_factory=lambda: defaultdict(Bucket))
    by_session: Dict[Tuple[str, str], Bucket] = field(default_factory=lambda: defaultdict(Bucket))
    context: Dict[Tuple[str, str], float] = field(default_factory=lambda: defaultdict(float))
    unpriced: set = field(default_factory=set)
    seen: set = field(default_factory=set)  # forked or resumed sessions copy earlier calls; count each call once

    def only(self, project: str) -> "Report":
        """The part about one project: names, models and files of the others are not for everybody."""
        own = lambda table: {key: value for key, value in table.items() if project == (key if isinstance(key, str) else key[0])}  # noqa: E731
        return Report(self.since, own(self.by_project), own(self.by_agent), own(self.by_model), own(self.by_session),
                      own(self.context), {m for m in self.unpriced if (project, m) in self.by_model})


def _kind(use: ts.ToolUse, agent_types: Dict[str, str]) -> str:
    """What a tool result is, coarse enough to compare across projects."""
    if use.name == "Read":
        return "Read " + Path(use.target).name
    if use.name == "Bash":
        match = FIRST_WORD.search(LEADING_NOISE.sub("", use.target))
        return "Bash " + (Path(match.group(0)).name if match else "?")
    if use.name in ("Agent", "Task"):
        return f"Agent {agent_types.get(use.tool_id, '?')} (report)"
    return use.name


def _agent_types(session_dir: Path) -> Tuple[Dict[str, str], Dict[str, str]]:
    """tool id -> subagent type, and transcript stem -> subagent type."""
    by_tool, by_file = {}, {}
    for meta in (session_dir / "subagents").glob("*.meta.json"):
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
        except ValueError:
            continue
        by_file[meta.name[:-len(".meta.json")]] = data.get("agentType", "?")
        if data.get("toolUseId"):
            by_tool[data["toolUseId"]] = data.get("agentType", "?")
    return by_tool, by_file


def _feed(report: Report, project: str, session: str, agent: str, path: Path, tool_types: Dict[str, str]) -> None:
    ledger = ts.read_ledger(path)
    calls = ledger.real_calls()
    window = [i for i, c in enumerate(calls)
              if ts.epoch(c.timestamp) >= report.since and c.message_id not in report.seen]
    if not window:
        return
    report.seen.update(calls[i].message_id for i in window)
    for i in window:
        call = calls[i]
        usd = ts.cost_usd(call.model, call.usage)
        if usd is None:
            report.unpriced.add(call.model)
        for bucket in (report.by_project[project], report.by_agent[(project, agent)],
                       report.by_model[(project, call.model)], report.by_session[(project, session)]):
            bucket.weighted += call.usage.weighted
            bucket.usd += usd or 0.0
            bucket.calls += 1
    # A tool result of n tokens is written once and re-read at every later call of that agent; the first call's context
    # (system prompt, tools, CLAUDE.md, hook output) is re-read too. An estimate to rank by, not to bill by.
    first = window[0]
    report.context[(project, f"fixed prefix ({agent})")] += calls[first].usage.context * ts.READ * (len(calls) - 1 - first)
    for i in window:
        for use in calls[i].tools:
            tokens = ledger.result_chars.get(use.tool_id, 0) / ts.CHARS_PER_TOKEN
            if tokens:
                report.context[(project, f"{agent}: {_kind(use, tool_types)}")] += \
                    tokens * (ts.WRITE_5M + ts.READ * (len(calls) - 1 - i))


def _project_name(folder: str, names: Dict[str, str]) -> str:
    if folder in names:
        return names[folder]
    for prefix, pid in names.items():  # a git worktree of a registered project counts for the project
        if folder.startswith(prefix + "--claude-worktrees-"):
            return pid
    return "other"


def build(projects: Dict[str, Path], since: float, root: Optional[Path] = None) -> Report:
    names = {encode(path): pid for pid, path in projects.items()}
    root = root or config.claude_config_dir() / "projects"
    report = Report(since)
    for folder in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
        project = _project_name(folder.name, names)
        for main in sorted(folder.glob("*.jsonl")):
            subagents = folder / main.stem / "subagents"
            tool_types, file_types = _agent_types(folder / main.stem)
            if main.stat().st_mtime >= since:
                _feed(report, project, main.stem[:8], "main", main, tool_types)
            for sub in sorted(subagents.glob("*.jsonl")):
                if sub.stat().st_mtime >= since:
                    _feed(report, project, main.stem[:8], file_types.get(sub.stem, "subagent"), sub, {})
    return report


def _k(tokens: float) -> str:
    return f"{tokens / 1000:,.0f}k"


def render(report: Report, top: int = 15) -> str:
    total = sum(b.weighted for b in report.by_project.values()) or 1.0
    since = time.strftime("%Y-%m-%d %H:%M", time.localtime(report.since))
    ranked = lambda table: sorted(table.items(), key=lambda x: -x[1].weighted)  # noqa: E731
    out = [f"# Claude usage since {since}", "",
           "weighted = input + 1.25 × 5-min cache write + 2 × 1-h cache write + 0.1 × cache read + 5 × output; "
           "$ = API list price, not a bill.", ""]
    if report.unpriced:
        out += [f"No price known for {', '.join(sorted(report.unpriced))}: counted as $0 (atlas/prices.json).", ""]
    out += ["## By project", "| project | weighted | share | calls | $ |", "|---|---|---|---|---|"]
    out += [f"| {pid} | {_k(b.weighted)} | {100 * b.weighted / total:.0f} % | {b.calls} | {b.usd:,.2f} |"
            for pid, b in ranked(report.by_project)]
    for title, table in (("By agent", report.by_agent), ("By model", report.by_model),
                         ("Costliest sessions", report.by_session)):
        out += ["", f"## {title}", "| project | what | weighted | calls | $ |", "|---|---|---|---|---|"]
        out += [f"| {pid} | {what} | {_k(b.weighted)} | {b.calls} | {b.usd:,.2f} |"
                for (pid, what), b in ranked(table)[:top]]
    out += ["", "## What fills the context (estimated lifetime cost)", "| project | what | weighted |", "|---|---|---|"]
    out += [f"| {pid} | {what} | {_k(cost)} |"
            for (pid, what), cost in sorted(report.context.items(), key=lambda x: -x[1])[:top]]
    return "\n".join(out) + "\n"
