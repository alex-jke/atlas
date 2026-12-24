"""Paths and the local configuration (local/config.json, git-ignored). Everything personal lives under local/."""
from __future__ import annotations

import copy
import json
import os
import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Pattern, Tuple

CHECKOUT = Path(__file__).resolve().parent.parent
LOCAL_ENV = "ATLAS_LOCAL"  # tests; or a private folder/repo of your own for the local data
CACHE_ENV = "ATLAS_CACHE"
CONFIG_NAME = "config.json"

MODULES = {
    "second_model": "Hand bulk reading, drafts and reviews to a second model (Gemini via agy, Ollama, any command)",
    "board": "Shared board of servers/GPUs: projects claim before they launch, clashes are refused",
    "watchdog": "Every 15 min: notify when a background session waits for you or asks a question",
    "remote_control": "Keep a Claude Remote Control entry point into the hub running (reach it from your phone)",
    "weekly_review": "Once a week: turn the transcripts into at most five verified bottlenecks of your setup",
    "updates": "Queue of outgoing updates (email or page) with a review window before anything is sent",
    "overview": "Local web page (127.0.0.1): sessions, board, inboxes, desk, tickets",
    "away": "Away mode: while you are away, permission prompts and questions are refused, so no session waits for you",
}

DEFAULTS: Dict[str, Any] = {
    "version": 1,
    "owner": "",
    "code_root": "",
    "claude": {"command": "claude", "config_dir": "", "spawn_model": "sonnet", "hard_model": "opus"},
    # auto: plan limits from the status line when the plan reports them, else no limit is known (warn, do not refuse).
    # plan: refuse to start sessions while no plan reading exists. usd: pace a weekly amount. none: never refuse.
    "budget": {"mode": "auto", "weekly_usd": 0},
    "context_nudge_k": 110,
    "scheduler": "none",
    "notify": {"method": "none", "command": [], "ntfy_server": "https://ntfy.sh", "ntfy_topic_env": "ATLAS_NTFY_TOPIC"},
    "modules": {name: False for name in MODULES},
    # data_rule: "public-only" refuses files of projects that accept private messages, and everything under local/.
    "second_model": {"preset": "agy", "model": "", "command": [], "data_rule": "public-only"},
    "board": {"servers": []},
    "watchdog": {"wait_min": 10, "auto_clear": False, "clear_context_k": 150, "clear_idle_min": 60},
    "weekly_review": {"weekday": 0, "hour": 15, "minute": 7, "start_session": True, "exclude_projects": []},
    "updates": {"review_hours": 12, "auto_send": False, "command": []},
    # ask: the one question "Do you like Atlas?" after a week. repo: owner/name on GitHub; empty = no star question.
    "feedback": {"ask": True, "repo": "alex-jke/atlas"},
}


class ConfigError(ValueError):
    """The configuration is missing something a command needs."""


def main_checkout() -> Path:
    """Background sessions can run in <checkout>/.claude/worktrees/<name>; the local data stays in the main checkout."""
    if CHECKOUT.parent.name == "worktrees" and CHECKOUT.parent.parent.name == ".claude":
        return CHECKOUT.parent.parent.parent
    return CHECKOUT


def local() -> Path:
    return Path(os.environ.get(LOCAL_ENV) or main_checkout() / "local").expanduser()


def cache() -> Path:
    """Shared between projects: a project's sandbox can be allowed to write ~/.cache but not the Atlas folder."""
    return Path(os.environ.get(CACHE_ENV) or "~/.cache/atlas").expanduser()


def hub_settings_path() -> Path:
    """The hub's own Claude Code settings for this machine; git ignores the file."""
    return main_checkout() / ".claude" / "settings.local.json"


def config_path() -> Path:
    return local() / CONFIG_NAME


def exists() -> bool:
    return config_path().is_file()


def merge(base: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in extra.items():
        out[key] = merge(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


def load() -> Dict[str, Any]:
    if not exists():
        return copy.deepcopy(DEFAULTS)
    try:
        return merge(DEFAULTS, json.loads(config_path().read_text(encoding="utf-8")))
    except ValueError as exc:
        raise ConfigError(f"{config_path()} is not valid JSON ({exc}); fix it or run `atlas setup` again") from exc


def save(config: Dict[str, Any]) -> Path:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def set_value(config: Dict[str, Any], dotted: str, raw: str) -> None:
    """`modules.board=true`: the type follows the default value; unknown keys are refused."""
    keys = dotted.split(".")
    default: Any = DEFAULTS
    node = config
    for key in keys[:-1]:
        default = default.get(key) if isinstance(default, dict) else None
        if not isinstance(default, dict):
            raise ConfigError(f"unknown setting '{dotted}'")
        node = node.setdefault(key, {})
    if not isinstance(default, dict) or keys[-1] not in default:
        raise ConfigError(f"unknown setting '{dotted}'")
    node[keys[-1]] = _typed(dotted, raw, default[keys[-1]])


SHELL_OPERATORS = "();<>|&"


@dataclass(frozen=True)
class Interpreter:
    """How a program that runs code reads its options. `flags` are the options known to take no value: a word after any
    other option may be its value, so it does not count as the script."""
    code: str  # letters of the options whose value is program text
    flags: str
    long_code: Tuple[str, ...] = ()
    code_ends_options: bool = False  # what follows the program text is only data
    is_shell: bool = False
    opens_arguments: str = ""  # letters after which it opens its arguments as files; perl runs "command |" then
    whole_flag: Optional[Pattern[str]] = None  # words that are one option without a further value


PERL_FLAG = re.compile(r"^-(C[IOESioADLa\d]*|0[0-7]*)$")  # their value is part of the word
_SHELL = Interpreter("c", "abefhiklmnptuvxBCEHP", code_ends_options=True, is_shell=True)
INTERPRETERS = (
    (re.compile(r"^(r?ba|z|da|a|[mp]?dk|m?k|t?c|)sh[\d.]*$"), _SHELL),
    (re.compile(r"^(python|pypy)[\d.]*t?(-\w+)?$"), Interpreter("c", "bBdEiIOPqsSuvx", code_ends_options=True)),
    (re.compile(r"^fish$"), Interpreter("cC", "ilnNP", ("--command", "--init-command"))),
    (re.compile(r"^osascript$"), Interpreter("e", "i")),
    (re.compile(r"^perl[\d.]*$"), Interpreter("eE", "acflnpCStTuUwWX", opens_arguments="anpF", whole_flag=PERL_FLAG)),
    (re.compile(r"^ruby[\d.]*$"), Interpreter("e", "alnpw", opens_arguments="anpF")),
    (re.compile(r"^(node|nodejs)[\d.]*$"), Interpreter("ep", "ci", ("--eval", "--print"))),
    (re.compile(r"^php[\d.]*$"), Interpreter("rBRE", "nqC", ("--run", "--process-begin", "--process-code", "--process-end"))),
    (re.compile(r"^(lua(jit)?[\d.]*|rscript|swift)$"), Interpreter("e", "")),
    (re.compile(r"^expect$"), Interpreter("c", "")),
    (re.compile(r"^[gmn]?awk$"), Interpreter("", "")),
)
LONG_FLAGS = {"--norc", "--noprofile", "--login", "--posix", "--verbose", "--no-rcs", "--no-warnings", "--experimental-strip-types",
              "--enable-source-maps"}  # take no value
CODE_OPTION = re.compile(r"^-[A-Za-z]*[ceEpr]|^--(eval|print|command|run)")
# These hand their arguments to a shell as one line, wherever a word stands.
JOINS_ARGUMENTS = {"ssh", "eval", "su", "tmux"}
PLACEHOLDER = re.compile(r"\{(title|message|file|prompt|model)\}")
SHELL_EXAMPLE = """["sh", "-c", "echo \\"$1\\" >> ~/notes.log", "sh", "{message}"]"""


def _has_operator(raw: str) -> bool:
    """A shell operator outside quotes; a quoted one is ordinary text."""
    quote, escaped = "", False
    for char in raw:
        if escaped:
            escaped = False
        elif char == "\\" and quote != "'":
            escaped = True
        elif quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char in SHELL_OPERATORS:
            return True
    return False


def _command_list(name: str, raw: str) -> List[str]:
    """One command line as typed, split into words. It runs without a shell, so shell operators are refused, not ignored."""
    try:
        words = shlex.split(raw)
    except ValueError as exc:
        raise ConfigError(f"{name}: {exc}") from None
    if _has_operator(raw):
        raise ConfigError(f"{name} runs without a shell, so > | & ; ( ) do not work. Put the line into a script of your own, "
                          f"or write a JSON list whose texts are arguments of the shell line, for example {SHELL_EXAMPLE}")
    return [os.path.expanduser(word) for word in words]


class _Options:
    """Follows the options of one interpreter until its program is certain: from then on, words are only data to it."""

    def __init__(self, spec: Interpreter) -> None:
        self.spec, self.fixed = spec, False
        self._values = 0  # so many of the next words belong to options
        self._code_next = self._has_code = self._ended = self._module = self._opens = False
        self.names_itself = False  # the next word is only $0, the name a shell gives to its program text

    def _short(self, letters: str) -> None:
        for at, letter in enumerate(letters):
            rest = letters[at + 1:]
            self._opens = self._opens or letter in self.spec.opens_arguments
            if letter in self.spec.code and self.spec.is_shell:
                self._code_next = True  # the program text is the first word after all options
            elif letter in self.spec.code:
                self._has_code = True
                self._values = max(self._values, int(not rest or set(rest) <= set(self.spec.code)))
                return
            elif letter in self.spec.flags:
                continue
            elif self.spec.is_shell:
                self._values += 1
            else:
                self._module = letter == "m" and self.spec.code_ends_options
                self._values = max(self._values, int(not rest))
                return

    def take(self, word: str) -> None:
        """The next word, which holds no placeholder. A word that looks like an option is always read as one, even where a value
        could stand: `--norc` might take none, and then the word is a real option."""
        is_option = not self._ended and len(word) > 1 and (word[0] == "-" or word[0] == "+" and self.spec.is_shell)
        if is_option and self.spec.whole_flag and self.spec.whole_flag.match(word):
            return
        if is_option and word != "--":
            if word.startswith("--"):
                self._has_code = self._has_code or word.partition("=")[0] in self.spec.long_code
                self._values = max(self._values, int("=" not in word and word not in LONG_FLAGS))
            else:
                self._short(word[1:])
            self.fixed = not self._values and self._certain()
        elif self._values:
            self._values -= 1
            self.fixed = not self._values and self._certain()
        elif word == "--" and not self._ended:
            self._ended, self.fixed = True, self._has_code and not self._opens
        elif word != "-":
            self.fixed, self.names_itself = not self._opens, self._code_next

    def _certain(self) -> bool:
        return self._module or self._has_code and self.spec.code_ends_options


ENV_SPLIT = re.compile(r"^(-[iv0]*S|--split-string)")


def _is_env_option(before: List[str]) -> bool:
    """Whether the word after `before` still belongs to `env`: only options and NAME=VALUE stand between."""
    starts = [i for i, word in enumerate(before) if os.path.basename(word) == "env"]
    between = before[starts[-1]:] if starts else []
    return bool(starts) and all(word.startswith("-") or "=" in word or previous in ("-u", "-C", "-P", "--unset", "--chdir")
                                for previous, word in zip(between, between[1:]))


def check_command(name: str, words: List[str]) -> None:
    """A placeholder inside program text would let a message (say, a session's question) run as code. So it has to be a word
    of its own, and a program that runs code has to have its program (a script, or the text after -c) before it. The list of such
    programs is not complete; when the options are unclear the command is refused."""
    program, options = "", None
    for number, word in enumerate(words):
        base = os.path.basename(word).lower()
        if PLACEHOLDER.search(word):
            if not PLACEHOLDER.fullmatch(word):
                raise ConfigError(f"{name}: in '{word}' the text could run as code. A placeholder must be a word of its own: "
                                  f"--title {{title}}, not --title={{title}}; for a shell line, for example {SHELL_EXAMPLE}")
            if number == 0 or program in JOINS_ARGUMENTS or options and not options.fixed:
                raise ConfigError(f"{name}: '{word}' would be run as code by {program or 'the system'}, or read as one of its options, "
                                  "and so would whatever stands in the text. Put it after a script of your own, or after the "
                                  f"program text and '--', for example {SHELL_EXAMPLE}")
            if options:
                options.names_itself = False
            continue
        if program in JOINS_ARGUMENTS:
            continue
        if ENV_SPLIT.match(word) and _is_env_option(words[:number]):
            program, options = "eval", None  # env -S splits its argument into a command line
            continue
        if options and not options.fixed:
            options.take(word)
            continue
        if options and options.names_itself:
            options.names_itself = False
            other = any(p.match(base) and spec is not _SHELL for p, spec in INTERPRETERS)  # no usual $0
            if not other and not any(CODE_OPTION.match(w) for w in words[number + 1:]):  # sh -c '"$0" "$@"' bash -c TEXT does run bash
                continue
            if not PLACEHOLDER.search("".join(words[number + 1:number + 2])):
                check_command(name, words[number + 1:])  # with "$@" alone the next word is the program
        found = next((spec for pattern, spec in INTERPRETERS if pattern.match(base)), None)
        if found or base in JOINS_ARGUMENTS:
            program, options = base, _Options(found) if found else None


def fill_command(name: str, words: List[str], values: Dict[str, str]) -> List[str]:
    """The words with their placeholders filled, in one pass: a placeholder inside a value stays as it is."""
    check_command(name, words)
    return [PLACEHOLDER.sub(lambda m: values.get(m[1], m[0]), word) for word in words]


def _json_list(name: str, raw: str) -> List[str]:
    try:
        return [str(item) for item in json.loads(raw)]
    except ValueError as exc:
        raise ConfigError(f"{name}: not a JSON list ({exc})") from None


def _typed(name: str, raw: str, default: Any) -> Any:
    if isinstance(default, bool):
        if raw.lower() in ("true", "yes", "on", "1"):
            return True
        if raw.lower() in ("false", "no", "off", "0"):
            return False
        raise ConfigError(f"{name}: expected yes or no, got '{raw}'")
    if isinstance(default, (int, float)):
        try:
            return float(raw) if "." in raw else int(raw)
        except ValueError:
            raise ConfigError(f"{name}: expected a number, got '{raw}'") from None
    if isinstance(default, list) and name.endswith(".command"):
        words = _json_list(name, raw) if raw.strip().startswith("[") else _command_list(name, raw)
        check_command(name, words)
        return words
    if isinstance(default, list):
        if raw.strip().startswith("["):
            return _json_list(name, raw)
        return [item.strip() for item in raw.split(",") if item.strip()]
    if isinstance(default, dict):
        raise ConfigError(f"{name} is a group; set one of {', '.join(name + '.' + k for k in default)}")
    return raw


def owner() -> str:
    return load()["owner"] or "the user"


def enabled(module: str) -> bool:
    return bool(load()["modules"].get(module))


def require(module: str) -> None:
    if not enabled(module):
        raise ConfigError(f"module '{module}' is off. Turn it on with: atlas setup --set modules.{module}=yes")


def code_root() -> Path:
    root = load()["code_root"]
    return Path(root).expanduser() if root else main_checkout().parent


def claude_config_dir() -> Path:
    configured = load()["claude"]["config_dir"] or os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude"
    return Path(configured).expanduser()


def claude_env() -> Dict[str, str]:
    """CLAUDE_CONFIG_DIR is set only for a non-default folder: setting it moves Claude Code's own state file."""
    env = dict(os.environ)
    if claude_config_dir() != Path.home() / ".claude":
        env["CLAUDE_CONFIG_DIR"] = str(claude_config_dir())
    else:
        env.pop("CLAUDE_CONFIG_DIR", None)
    return env


def summary(config: Dict[str, Any]) -> List[str]:
    on = [name for name, value in config["modules"].items() if value]
    return [
        f"owner: {config['owner'] or '(not set)'}",
        f"projects folder: {config['code_root'] or '(not set)'}",
        f"claude: {config['claude']['command']} (config dir {config['claude']['config_dir'] or '~/.claude'}, "
        f"sessions start on {config['claude']['spawn_model']})",
        f"budget: {config['budget']['mode']}"
        + (f", {config['budget']['weekly_usd']} USD per week" if config["budget"]["mode"] == "usd" else ""),
        f"scheduler: {config['scheduler']} · notifications: {config['notify']['method']}",
        f"modules on: {', '.join(on) or 'none'}",
    ]
