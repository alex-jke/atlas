import json
import subprocess
import sys
import time
import unittest
from unittest import mock

from support import ROOT, AtlasCase, git
from atlas import away, config, notify, overview, second_model, secrets, setup, updates, watchdog

SCAN = ROOT / "templates/base/.claude/tools/scan_private.py"


class Scan(AtlasCase):
    def scan(self, folder, *args):
        return subprocess.run([sys.executable, "-I", str(SCAN), str(folder), *args], capture_output=True, text=True)

    def test_finds_private_strings_also_in_the_history(self):
        home = "/Users/" + "somebody/x"
        folder = self.repo(files={"a.txt": f"{home}\n"})
        self.assertEqual(self.scan(folder).returncode, 1)
        (folder / "a.txt").write_text("clean\n")
        git(folder, "commit", "-qam", "clean")
        self.assertEqual(self.scan(folder).returncode, 0)
        self.assertIn("home folder", self.scan(folder, "--history").stdout)

    def test_own_terms_and_accepted_findings(self):
        folder = self.repo(files={"a.txt": "box-seventeen\n"})
        terms = self.home / "terms"
        terms.write_text("box-\\w+\n")
        result = self.scan(folder, "--terms", str(terms))
        self.assertEqual(result.returncode, 1)
        (folder / ".git/info").mkdir(exist_ok=True)
        (folder / ".git/info/known-private-hits").write_text(result.stdout.splitlines()[0] + "\n")
        self.assertEqual(self.scan(folder, "--terms", str(terms)).returncode, 0)

    def test_pre_push_hook_blocks(self):
        self.configure()
        folder = self.connect()
        subprocess.run([".claude/tools/pre_push_scan.sh", "--install"], cwd=folder, check=True, capture_output=True)
        push = lambda: subprocess.run([str(folder / ".git/hooks/pre-push")], cwd=folder, capture_output=True).returncode  # noqa: E731
        self.assertEqual(push(), 0)
        (folder / "b.txt").write_text("ghp_" + "a" * 36)
        git(folder, "add", "b.txt")
        git(folder, "commit", "-qm", "b")
        self.assertEqual(push(), 1)

    def test_this_repository_is_clean(self):
        if not (ROOT / ".git").exists():
            self.skipTest("not a git checkout")
        result = self.scan(ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class SecondModel(AtlasCase):
    def setUp(self):
        super().setUp()
        self.prompt, self.out = self.home / "p.md", self.home / "o.md"
        self.prompt.write_text("Summarise.")

    def test_custom_command_gets_the_prompt_on_stdin(self):
        self.configure("modules.second_model=yes", "second_model.preset=custom", "second_model.command=cat")
        self.assertEqual(self.atlas("ask", self.out, self.prompt)[0], 0)
        self.assertIn("Summarise.", self.out.read_text())

    def test_a_text_instead_of_a_prompt_file_is_explained(self):
        self.configure("modules.second_model=yes", "second_model.preset=custom", "second_model.command=cat")
        self.assertIn("must be a file", self.atlas("ask", self.out, "summarise this")[2])

    def test_private_projects_and_secrets_are_refused(self):
        self.configure("modules.second_model=yes", "second_model.preset=custom", "second_model.command=cat")
        folder = self.connect("demo", "--accepts", "private")
        self.assertEqual(self.atlas("ask", self.out, self.prompt, folder / "app.py")[0], 1)
        self.atlas("setup", "--set", "second_model.data_rule=all-but-secrets")
        self.assertEqual(self.atlas("ask", self.out, self.prompt, folder / "app.py")[0], 0)
        (folder / ".env").write_text("A=1")
        self.assertEqual(self.atlas("ask", self.out, self.prompt, folder / ".env")[0], 1)
        self.prompt.write_text("password: hunter2222")
        self.assertEqual(self.atlas("ask", self.out, self.prompt)[0], 1)

    def test_secret_patterns(self):
        for path in (".env", "a/.env.local", "x/id_ed25519", "k.pem", "credentials.json", ".aws/config"):
            self.assertTrue(secrets.is_secret_file(path), path)
        for path in ("environment.py", "README.md", "keyboard.py"):
            self.assertFalse(secrets.is_secret_file(path), path)


class Updates(AtlasCase):
    def test_nothing_is_sent_without_approval_or_a_check(self):
        self.configure("modules.updates=yes", f"updates.command=cp {{file}} {self.home / 'sent.txt'}")
        report = self.home / "r.txt"
        report.write_text("hello")
        self.assertEqual(self.atlas("updates", "queue", report, "--title", "T")[0], 1)
        self.assertEqual(self.atlas("updates", "queue", report, "--title", "T", "--checked", "me, by hand")[0], 0)
        self.assertEqual(updates.send_due(), [])
        self.assertFalse((self.home / "sent.txt").exists())
        self.assertEqual(self.atlas("updates", "approve", updates.items()[0]["id"])[0], 0)
        self.assertEqual((self.home / "sent.txt").read_text(), "hello")
        self.assertEqual(self.atlas("updates", "approve", updates.items()[0]["id"])[0], 1)


class Watchdog(AtlasCase):
    LIMITS = {**config.DEFAULTS["watchdog"], "auto_clear": True}

    def row(self, **kw):
        return {"id": "1", "sessionId": "s1", "name": "n", "project": "p", "kind": "background", "status": "idle",
                "state": "blocked", "alive": True, "ctx": 10, "idle_min": 20, "mtime": 5.0, **kw}

    def plan(self, row, told=None, limits=None):
        return watchdog.plan([row], {"p": True}, "", 0.0, told or {}, {}, limits or self.LIMITS, time.time())

    def test_one_notification_per_wait(self):
        first = self.plan(self.row())
        self.assertEqual(len(first["waits"]), 1)
        self.assertEqual(self.plan(self.row(), first["told"])["waits"], [])
        self.assertEqual(len(self.plan(self.row(mtime=9.0), first["told"])["waits"]), 1)

    def test_clears_only_big_idle_background_sessions_when_allowed(self):
        big = self.row(state="", ctx=200, idle_min=90)
        self.assertEqual(len(self.plan(big)["clear"]), 1)
        self.assertEqual(self.plan(big, limits=config.DEFAULTS["watchdog"])["clear"], [])
        for other in ({"kind": "interactive"}, {"ctx": 20}, {"status": "busy"}, {"idle_min": 5}, {"project": "q"}):
            self.assertEqual(self.plan({**big, **other})["clear"], [], other)

    def test_waiting_session_reaches_the_notifier(self):
        self.configure("modules.watchdog=yes", "notify.method=command", f'notify.command=["sh","-c","echo \\"$0\\" >> {self.home}/n","{{message}}"]')
        watchdog.run(False, [self.row()])
        watchdog.run(False, [self.row()])
        self.assertEqual((self.home / "n").read_text().count("claude attach 1"), 1)


class Notify(AtlasCase):
    def test_off_and_secrets(self):
        self.configure()
        self.assertFalse(notify.push("t", "m")[0])
        self.configure("notify.method=command", "notify.command=true")
        self.assertTrue(notify.push("t", "m")[0])
        self.assertFalse(notify.push("t", "token ghp_" + "a" * 36)[0])


class Commands(AtlasCase):
    def test_a_command_is_typed_like_in_a_terminal(self):
        script = self.home / "bin" / "note"
        script.write_text('#!/bin/sh\nprintf "%s|" "$@" > "$HOME/n"\n')
        script.chmod(0o755)
        self.configure("notify.method=command", "notify.command=~/bin/note 'two words' a,b {title} {message}")
        self.assertEqual(self.atlas("notify", "T", "it's; here")[0], 0)
        self.assertEqual((self.home / "n").read_text(), "two words|a,b|T|it's; here|")

    def test_shell_operators_are_refused_with_a_way_out_that_works(self):
        self.configure("notify.method=command")
        for bad in ("echo {message} >> n.log", "a | b", "a && b", "echo 'open"):
            code, _, err = self.atlas("setup", "--set", f"notify.command={bad}")
            self.assertEqual(code, 1, bad)
        code, _, err = self.atlas("setup", "--set", "notify.command=echo {message} > n")
        example = err[err.index("["):].strip()
        self.assertEqual(self.atlas("setup", "--set", f"notify.command={example}")[0], 0)
        self.assertEqual(self.atlas("notify", "T", 'say "hi" $HOME')[0], 0)
        self.assertEqual((self.home / "notes.log").read_text(), 'say "hi" $HOME\n')

    def test_a_text_never_becomes_code(self):
        self.configure("notify.method=command")
        for bad in ('["sh", "-c", "echo {message}"]', '["/bin/bash", "-x", "-lc", "echo \'{title}\'"]', "sh -c 'echo {message}'",
                    '["osascript", "-e", "display notification \\"{message}\\""]', "env python3 -c 'print(\"{message}\")'",
                    "ssh box notify {message}"):
            code, _, err = self.atlas("setup", "--set", f"notify.command={bad}")
            self.assertEqual(code, 1, bad)
            self.assertIn("run as code", err)
        settings = config.load()  # written by hand, or by an older version
        settings["notify"]["command"] = ["sh", "-c", "echo {message}"]
        config.save(settings)
        ok, why = notify.push("T", f"x; touch {self.home / 'injected'}")
        self.assertFalse(ok)
        self.assertIn("run as code", why)
        self.assertFalse((self.home / "injected").exists())

    def test_program_text_in_any_form_is_refused(self):
        for bad in (["python3", "-cprint('{message}')"], ["osascript", '-ereturn "{message}"'], ["bash", "-cx", "echo '{message}'"],
                    ["n", "--title={title}"], ["{message}"], ["bash", "-cx", "{message}"], ["bash", "-c", "--", "{message}"],
                    ["bash", "-O", "extglob", "-c", "{message}"], ["bash", "-co", "pipefail", "{message}"], ["bash", "{message}"],
                    ["python3", "-W", "ignore", "-c", "{message}"], ["python3", "-Ic", "{message}"], ["python3", "-m", "{message}"],
                    ["osascript", "-l", "JavaScript", "-e", "{message}"], ["osascript", "-ie", "{message}"],
                    ["osascript", "-e", "return 1", "{title}", "{message}"], ["perl", "-ne", "{message}"], ["perl", "-e", "1", "{message}"],
                    ["node", "--eval", "{message}"], ["node", "-r", "x", "-e", "{message}"], ["node", "-pe", "1", "{message}"],
                    ["fish", "-c", "x", "{message}"], ["/BIN/BASH", "-c", "{message}"], ["ssh", "box", "sh", "n.sh", "{message}"],
                    ["sh", "-c", '"$0" "$@"', "bash", "-c", "{message}"], ["sh", "-c", '"$@"', "{title}", "sh", "-c", "{message}"],
                    ["env", "-i", "zsh", "-lc", "{message}"],
                    ["bash", "--norc", "-o", "pipefail", "-c", "{message}"], ["bash", "-E", "-o", "pipefail", "-c", "{message}"],
                    ["bash", "-p", "-O", "extglob", "-c", "{message}"], ["zsh", "--no-rcs", "-o", "pipefail", "-c", "{message}"],
                    ["bash", "-Z", "-o", "pipefail", "-c", "{message}"], ["bash", "--unknown", "-o", "pipefail", "-c", "{message}"],
                    ["node", "--no-warnings", "-r", "fs", "-e", "{message}"], ["perl", "-C", "-I", "lib", "-e", "{message}"],
                    ["ruby", "--disable-gems", "-r", "json", "-e", "{message}"], ["env", "-S", "{message}"], ["env", "-S", "sh -c", "{message}"],
                    ["perl", "-pe", "s/a/b/", "--", "{message}"], ["perl", "-ne", "1", "--", "x", "{message}"], ["awk", "{message}"],
                    ["python3-intel64", "-c", "{message}"], ["lua", "-e", "{message}"],
                    ["bash", "-c", 'exec "$@"', "bash", "sh", "-c", "{message}"], ["sh", "-c", '"$@"', "sh", "python3", "-c", "{message}"],
                    ["bash", "-c", '. ~/.env; exec "$@"', "bash", "node", "-e", "{message}"], ["perl", "-CSe", "1", "-e", "{message}"],
                    ["sh", "-c", '"$@"', "sh", "env", "bash", "-c", "{message}"], ["env", "-ivS", "sh -c", "{message}"],
                    ["sh", "-c", '"$0" "$@"', "python3", "-O", "{message}"],
                    ["env", "-u", "X", "A=1", "-S", "sh -c", "{message}"], ["bash", "run.sh", "sh", "-c", "{message}"]):
            with self.assertRaises(config.ConfigError, msg=bad):
                config.check_command("x", bad)

    def test_working_commands_are_accepted(self):
        for good in (["python3", "send.py", "-c", "{message}"], ["bash", "notify.sh", "-e", "{title}"],
                     ["python3", "-m", "mailer", "-c", "{message}"], ["python3", "-u", "send.py", "{message}"],
                     ["python3", "-c", "import sys", "{message}"], ["bash", "-euo", "pipefail", "n.sh", "{message}"],
                     ["bash", "-lc", 'n "$1"', "sh", "{message}"], ["sh", "-c", 'n "$0"', "{message}"],
                     ["osascript", "-e", "on run argv", "-e", "end run", "--", "{title}", "{message}"], ["osascript", "n.scpt", "{title}"],
                     ["perl", "-e", "print @ARGV", "--", "{message}"], ["node", "n.mjs", "-e", "{message}"], ["cp", "{file}", "x"],
                     ["env", "A=1", "python3", "n.py", "{message}"],
                     ["node", "--no-warnings", "n.js", "{message}"], ["bash", "--norc", "n.sh", "{message}"], ["bash", "-p", "n.sh", "{message}"],
                     ["bash", "-Eeuo", "pipefail", "n.sh", "{message}"], ["perl", "-C", "n.pl", "{message}"],
                     ["perl", "-CSD", "n.pl", "{message}"], ["perl", "-0", "n.pl", "{message}"], ["env", "A=1", "mail", "-S", "x", "{message}"],
                     ["sh", "-c", 'n "$@"', "sh", "--title", "{title}", "{message}"], ["awk", "{print}", "{file}"], ["agy", "-p", "{prompt}", "--model", "{model}"]):
            config.check_command("x", good)

    def test_a_title_is_no_option_of_the_desktop_notifier(self):
        with mock.patch("platform.system", return_value="Darwin"):
            command = notify._desktop("-e", "return 5")
        self.assertEqual(command[-3:], ["--", "-e", "return 5"])

    def test_setup_names_a_command_that_no_longer_passes(self):
        self.configure()
        settings = config.load()
        settings["notify"].update(method="command", command=["n", "--title={title}"])
        config.save(settings)
        self.assertIn("will not run any more", self.atlas("setup", "--yes")[1])

    def test_a_placeholder_in_a_text_stays_text(self):
        self.assertEqual(config.fill_command("x", ["n", "{title}", "{message}"], {"title": "{message}", "message": "m"}),
                         ["n", "{message}", "m"])

    def test_a_quoted_operator_is_text(self):
        self.configure("notify.method=command", "notify.command=n '>' \"a|b\" c\\;d")
        self.assertEqual(config.load()["notify"]["command"], ["n", ">", "a|b", "c;d"])

    def test_the_current_command_can_be_typed_back_in(self):
        self.configure("updates.command=send 'a b' {file}")
        before = config.load()["updates"]["command"]
        settings = config.load()
        config.set_value(settings, "updates.command", setup.shown(settings, "updates.command"))
        self.assertEqual(settings["updates"]["command"], before)


class Away(AtlasCase):
    PROMPT = {"hook_event_name": "PermissionRequest", "tool_name": "Bash", "cwd": "/x", "tool_input": {"command": "secret-text"}}
    QUESTION = {"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion", "cwd": "/x"}

    def ask_hook(self, event):
        out = self.hook("away.py", json.dumps(event)).stdout
        return json.loads(out)["hookSpecificOutput"] if out else None

    def install(self):
        self.configure("modules.away=yes")
        self.assertEqual(self.atlas("away", "install", "--apply")[0], 0)

    def test_refuses_only_while_away_and_never_approves(self):
        self.install()
        self.assertIsNone(self.ask_hook(self.PROMPT))
        self.assertEqual(self.atlas("away", "on", "2")[0], 0)
        self.assertEqual(self.ask_hook(self.PROMPT)["decision"]["behavior"], "deny")
        self.assertEqual(self.ask_hook(self.QUESTION)["permissionDecision"], "deny")
        self.assertIsNone(self.ask_hook({**self.QUESTION, "tool_name": "Read"}))
        out = self.atlas("away", "off")[1]
        self.assertIn("/x\tBash", out)
        self.assertNotIn("secret-text", out)
        self.assertIsNone(self.ask_hook(self.PROMPT))

    def test_it_ends_by_itself(self):
        self.install()
        self.atlas("away", "on", "1")
        with mock.patch("time.time", return_value=time.time() + 3601):
            self.assertIsNone(away.decide(self.PROMPT))
        for hours in ("0", "121", "nan"):
            self.assertEqual(self.atlas("away", "on", hours)[0], 1, hours)

    def test_module_and_hooks_come_first(self):
        self.configure()
        self.assertIn("is off", self.atlas("away", "on")[2])
        self.configure("modules.away=yes")
        self.assertIn("away install", self.atlas("away", "on")[2])

    def test_install_and_uninstall_keep_the_users_settings(self):
        self.configure("modules.away=yes")
        path = self.home / ".claude" / "settings.json"
        mine = {"model": "opus", "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "true"}]}]}}
        path.write_text(json.dumps(mine))
        self.atlas("away", "install")
        self.assertEqual(json.loads(path.read_text()), mine)
        self.atlas("away", "install", "--apply")
        self.assertEqual(away.missing(), [])
        once = path.read_text()
        self.atlas("away", "install", "--apply")
        self.assertEqual(path.read_text(), once)
        for group in json.loads(once)["hooks"]["PermissionRequest"]:
            result = subprocess.run(["sh", "-c", group["hooks"][0]["command"]], input="{}", capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.atlas("away", "uninstall", "--apply")
        self.assertEqual(json.loads(path.read_text()), mine)


    def test_hooks_of_a_moved_atlas_are_replaced_and_removed(self):
        self.install()
        path = self.home / ".claude" / "settings.json"
        now = path.read_text()
        path.write_text(now.replace(f"{config.main_checkout()}/hooks", "/old/atlas/hooks"))
        self.assertIn("away install", self.atlas("away", "on")[2])
        moved = path.read_text()
        self.atlas("away", "install", "--apply")
        self.assertEqual(path.read_text(), now)
        path.write_text(moved)
        self.atlas("away", "uninstall", "--apply")
        self.assertEqual(json.loads(path.read_text()), {})

    def test_another_python_still_sees_the_hooks(self):
        self.install()
        path = self.home / ".claude" / "settings.json"
        with mock.patch.object(sys, "executable", "/other/venv/bin/python3"):
            self.assertEqual(self.atlas("away", "on")[0], 0)
        path.write_text(path.read_text().replace(sys.executable, "/deleted/venv/python3"))
        self.assertIn("away install", self.atlas("away", "on")[2])

    def test_every_backup_is_kept(self):
        path = self.home / ".claude" / "settings.json"
        path.write_text('{"model": "opus"}')
        self.install()
        self.atlas("away", "uninstall", "--apply")
        backups = [p.read_text() for p in path.parent.glob("settings.json.atlas-bak-*")]
        self.assertEqual(len(backups), 2)
        self.assertIn('{"model": "opus"}', backups)

    def test_all_config_folders_get_the_hooks(self):
        second = self.home / ".claude-second"
        second.mkdir()
        (second / "settings.json").write_text("{}")
        self.install()
        self.assertIn("away.py", (second / "settings.json").read_text())
        (second / "settings.json").write_text("{}")
        self.assertIn(".claude-second", self.atlas("away", "on")[2])

    def test_a_hook_of_the_user_in_the_same_group_stays(self):
        self.install()
        path = self.home / ".claude" / "settings.json"
        settings = json.loads(path.read_text())
        own = {"type": "command", "command": "python3 /x/bin/away.py hook"}
        settings["hooks"]["PreToolUse"][0]["hooks"].append(own)
        path.write_text(json.dumps(settings))
        self.atlas("away", "uninstall", "--apply")
        self.assertEqual(json.loads(path.read_text())["hooks"]["PreToolUse"][0]["hooks"], [own])


class Overview(AtlasCase):
    def test_page_escapes_and_files_stay_inside_the_projects(self):
        self.configure("modules.overview=yes")
        folder = self.connect()
        self.atlas("ticket", "new", "<script>alert(1)</script>")
        page = overview.page()
        self.assertNotIn("<script>alert(1)", page)
        (folder / ".env").write_text("A=1")
        self.assertIsNotNone(overview.safe_path(str(folder / "app.py"), [folder]))
        for bad in (folder / ".env", self.home / ".gitconfig", folder / ".." / "x"):
            self.assertIsNone(overview.safe_path(str(bad), [folder]), str(bad))


class Hooks(AtlasCase):
    def test_no_hook_fails_the_session_on_bad_input(self):
        self.configure()
        for name in ("hub_start.py", "context_nudge.py", "notices.py", "waiting.py", "inbox.py", "send_to_project.py",
                     "clear_question_guard.py", "statusline.py", "away.py"):
            for event in ("", "not json", "{}"):
                result = self.hook(name, event, "hub")
                self.assertEqual(result.returncode, 0, f"{name} {event!r}: {result.stderr}")

    def test_hub_start_offers_setup(self):
        self.assertIn("not set up yet", self.hook("hub_start.py", "{}").stdout)

    def test_weekly_review_is_not_late_on_the_first_day(self):
        self.configure("modules.weekly_review=yes")
        self.assertNotIn("weekly review", self.hook("hub_start.py", "{}").stdout)
        (config.local() / "state/weekly/enabled").write_text("2020-01-01")
        self.assertIn("ALARM: the weekly review has not run since", self.hook("hub_start.py", "{}").stdout)

    def test_clear_guard(self):
        ask = {"last_assistant_message": "Which of the two versions do you want?\nThen run /clear."}
        self.assertIn("block", self.hook("clear_question_guard.py", json.dumps(ask)).stdout)
        self.assertEqual(self.hook("clear_question_guard.py", json.dumps({"last_assistant_message": "Done. Run /clear."})).stdout, "")

    def test_context_nudge(self):
        self.configure()
        transcript = self.home / "t.jsonl"
        for tokens, expected in ((5000, False), (150000, True)):
            transcript.write_text(json.dumps({"type": "assistant", "timestamp": "2030-01-01T00:00:00Z", "message": {
                "id": "m", "model": "claude-x", "usage": {"input_tokens": tokens, "output_tokens": 1}, "content": []}}) + "\n")
            out = self.hook("context_nudge.py", json.dumps({"transcript_path": str(transcript)})).stdout
            self.assertEqual("/clear" in out, expected, tokens)


if __name__ == "__main__":
    unittest.main()
