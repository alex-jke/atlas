"""A throwaway home, projects folder and local data for each test. Nothing touches the real ones, nothing goes online."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "hooks"))

from atlas import cli, config, setup  # noqa: E402

FOUND = {"os": "TestOS", "scheduler": "none", "notify": "none", "tools": ["git"], "claude_version": "0", "python": "3",
         "claude_config_dirs": ["~/.claude"], "login": "unknown", "plan": "none reported", "code_folders": []}

FAKE_CLAUDE = """#!/usr/bin/env bash
echo "$PWD :: $*" >> "$HOME/claude-calls.log"
[ "$1" = agents ] && echo '[]'
exit 0
"""


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True).stdout


class AtlasCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.code = self.home / "code"
        self.code.mkdir()
        (self.home / ".claude").mkdir()
        (self.home / "bin").mkdir()
        fake = self.home / "bin" / "claude"
        fake.write_text(FAKE_CLAUDE)
        fake.chmod(0o755)
        keep = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ATLAS", "XDG", "GIT_"))}
        self.env = {**keep, "HOME": str(self.home), "ATLAS_LOCAL": str(self.home / "local"),
                    "ATLAS_CACHE": str(self.home / "cache"), "PATH": f"{self.home / 'bin'}:{os.environ['PATH']}",
                    "GIT_CONFIG_GLOBAL": str(self.home / ".gitconfig"), "GIT_CONFIG_NOSYSTEM": "1"}
        patcher = mock.patch.dict(os.environ, self.env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        # setup and onboarding write the hub's own settings; a test must never touch the real ones
        self.hub_settings = self.home / "hub-settings.local.json"
        hub = mock.patch.object(config, "hub_settings_path", lambda: self.hub_settings)
        hub.start()
        self.addCleanup(hub.stop)
        (self.home / ".gitconfig").write_text("[user]\n\tname = Dev\n\temail = dev@example.com\n[init]\n\tdefaultBranch = main\n")

    def configure(self, *assignments):
        settings = setup.base_settings(FOUND)
        for assignment in (f"code_root={self.code}", *assignments):
            config.set_value(settings, *assignment.split("=", 1))
        with contextlib.redirect_stdout(io.StringIO()):
            setup.finish(settings)

    def repo(self, name="demo", files=None):
        folder = self.code / name
        folder.mkdir()
        git(folder, "init", "-q")
        for path, text in (files or {"app.py": "x = 1\n"}).items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(text)
        git(folder, "add", "-A")
        git(folder, "commit", "-qm", "init")
        return folder

    def atlas(self, *args):
        """(exit code, stdout, stderr) of the command line tool, in this process."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(map(str, args)))
        return code, out.getvalue(), err.getvalue()

    def atlas_in(self, folder, *args):
        """The command line tool as called from `folder`."""
        before = os.getcwd()
        os.chdir(folder)
        try:
            return self.atlas(*args)
        finally:
            os.chdir(before)

    def connect(self, name="demo", *args, files=None):
        folder = self.repo(name, files)
        code, _, err = self.atlas("onboard", folder, "--offline", "--apply", *args)
        self.assertEqual(code, 0, err)
        return folder

    def hook(self, name, event, *args, env=None):
        return subprocess.run([sys.executable, str(ROOT / "hooks" / name), *args], input=event, capture_output=True,
                              text=True, env={**os.environ, **(env or {})})
