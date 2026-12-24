import contextlib
import io
import json
import os
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

from support import FOUND, ROOT, AtlasCase, git
from atlas import board, config, core, notices, setup, usage

MESSAGE = "---\nfrom: hub\nto: {to}\ntype: fact\ntitle: T\nscope: {scope}\ndate: 2030-01-01\n---\n{body}\n"


class Setup(AtlasCase):
    def test_set_validates_and_keeps_the_rest(self):
        self.configure("owner=Sam")
        self.assertEqual(self.atlas("setup", "--set", "modules.board=yes")[0], 0)
        self.assertEqual((config.load()["owner"], config.enabled("board")), ("Sam", True))
        for bad in ("modules.nope=yes", "budget.mode=usd", "scheduler=foo", "code_root=/does/not/exist"):
            self.assertEqual(self.atlas("setup", "--set", bad)[0], 1, bad)
        self.assertEqual(config.load()["budget"]["mode"], "none")

    def test_modules_are_off_by_default(self):
        self.assertFalse(any(config.DEFAULTS["modules"].values()))
        self.configure()
        for command in (["board", "list"], ["watchdog"], ["updates", "list"], ["schedule", "show", "watchdog"]):
            code, _, err = self.atlas(*command)
            self.assertEqual(code, 1, command)
            self.assertIn("is off", err)

    def test_custom_config_dir_without_a_standard_one(self):
        (self.home / ".claude").rmdir()
        other = self.home / "cfg"
        other.mkdir()
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(other)}):
            code, _, err = self.atlas("setup", "--yes")
            self.assertEqual(code, 0, err)
            self.assertEqual(config.claude_config_dir(), other)

    def test_no_config_dir_at_all(self):
        (self.home / ".claude").rmdir()
        code, _, err = self.atlas("setup", "--yes")
        self.assertEqual(code, 0, err)

    def test_a_refused_answer_is_not_the_next_default(self):
        settings, prompts = setup.base_settings(FOUND), []

        def answer(prompt):
            prompts.append(prompt)
            return "bogus" if "pace usage" in prompt and len([p for p in prompts if "pace usage" in p]) == 1 else ""

        with mock.patch("builtins.input", answer), contextlib.redirect_stdout(io.StringIO()):
            setup.interactive(settings, FOUND)
        self.assertEqual(settings["budget"]["mode"], "none")
        self.assertFalse([p for p in prompts if "bogus" in p])

    def test_settings_that_would_fail_later_are_named(self):
        self.configure()
        out = self.atlas("setup", "--set", "modules.updates=yes", "--set", "modules.weekly_review=yes", "--set",
                         "modules.second_model=yes")[1]
        self.assertIn("updates.command is empty", out)
        self.assertIn("no draft from the second model", out)

    def test_the_hub_may_not_edit_projects_but_itself(self):
        self.hub_settings.write_text(json.dumps({"permissions": {"deny": ["Read(~/mine/**)"]}}))
        folder, hub = self.repo("demo"), self.repo("hub")
        with mock.patch.object(config, "main_checkout", lambda: hub):
            self.atlas("setup", "--set", f"code_root={self.code}")
            denies = json.loads(self.hub_settings.read_text())["permissions"]["deny"]
            self.assertEqual(denies, ["Read(~/mine/**)", "Edit(~/code/demo/**)", "Write(~/code/demo/**)"])
            self.assertEqual(self.atlas("onboard", folder, "--offline", "--apply")[0], 0)
            self.assertTrue((folder / ".claude/hub/inbox").is_dir())
            folder.rename(self.home / "gone")
            (config.local() / "projects/demo.md").unlink()
            self.atlas("setup", "--yes")
        self.assertEqual(json.loads(self.hub_settings.read_text())["permissions"]["deny"], ["Read(~/mine/**)"])

    def test_questions_are_json(self):
        code, out, _ = self.atlas("setup", "--questions")
        self.assertEqual(code, 0)
        self.assertIn("owner", [q["key"] for q in json.loads(out)["questions"]])


class Knowledge(AtlasCase):
    def test_shipped_kb_is_valid_and_found(self):
        self.configure()
        code, out, _ = self.atlas("check")
        self.assertEqual(code, 0, out)
        self.assertIn("lesson.hooked-rules-hold", self.atlas("find", "hooks", "hold")[1])
        self.assertIn("no match", self.atlas("find", "zzzz")[1])

    def private_entry(self):
        (config.local() / "kb" / "machine.x.md").write_text(
            "---\nid: machine.x\nkind: machine\ntitle: zebra box\nscope: private\nowner: a\nverified: 2030-01-01\nsource: s\n---\nzebra text\n")
        (config.local() / "kb" / "lesson.y.md").write_text(
            "---\nid: lesson.y\nkind: lesson\ntitle: zebra open\nscope: public\nverified: 2030-01-01\nsource: s\n---\n")

    def test_private_entries_do_not_reach_a_public_project(self):
        self.configure()
        self.private_entry()
        closed = self.connect("closed", "--accepts", "private")
        folder = self.connect("open", "--accepts", "public")
        outside = self.home / "elsewhere"
        git(folder, "worktree", "add", "-q", str(outside))
        for place in (folder, outside):
            code, out, _ = self.atlas_in(place, "find", "zebra")
            self.assertEqual(code, 0)
            self.assertIn("lesson.y", out)
            self.assertNotIn("machine.x", out)
            self.assertNotIn("closed", self.atlas_in(place, "find", "closed")[1])
            self.assertIn("no match", self.atlas_in(place, "find", "zebra", "--scope", "private")[1])
            for name in ("machine.x", "closed"):
                code, out, err = self.atlas_in(place, "show", name)
                self.assertEqual((code, out), (1, ""), name)
                self.assertNotIn("zebra", err)
            self.assertEqual(self.atlas_in(place, "show", "open")[0], 0)
            self.assertEqual(self.atlas_in(place, "show", "lesson.y")[0], 0)
        self.assertIn("zebra text", self.atlas_in(closed, "show", "machine.x")[1])
        self.assertIn("machine.x", self.atlas("find", "zebra")[1])

    def test_a_broken_private_entry_is_not_quoted_to_a_public_project(self):
        self.configure()
        folder = self.connect("open", "--accepts", "public")
        (config.local() / "kb" / "x.md").write_text("---\nzebra without a colon\n---\n")
        for args in (["find", "x"], ["show", "x"]):
            self.assertNotIn("zebra", "".join(map(str, self.atlas_in(folder, *args))))
        (config.local() / "projects" / "x.md").write_text("---\nzebra without a colon\n---\n")
        for args in (["find", "x"], ["notice", "read"], ["usage"]):
            code, _, err = self.atlas_in(folder, *args)
            self.assertEqual((code, "zebra" in err), (1, False), err)
        self.assertIn("zebra", self.atlas("show", "x")[2])

    def test_a_repository_atlas_does_not_know_counts_as_public(self):
        self.configure("modules.board=yes")
        self.private_entry()
        self.connect("closed", "--accepts", "private")
        clone = self.repo("second-clone")
        self.assertNotIn("machine.x", self.atlas_in(clone, "find", "zebra")[1])
        self.assertEqual(self.atlas_in(clone, "show", "machine.x")[0], 1)
        self.assertEqual(self.atlas_in(clone, "notice", "read", "--project", "hub")[0], 1)
        self.assertEqual(self.atlas_in(clone, "board", "release", "one", "--project", "closed")[0], 1)
        self.assertIn("machine.x", self.atlas_in(self.home, "find", "zebra")[1])  # a terminal
        (clone / ".git/HEAD").write_text("")  # git calls this no repository
        self.assertNotIn("machine.x", self.atlas_in(clone, "find", "zebra")[1])
        with mock.patch("atlas.core.subprocess.run", side_effect=FileNotFoundError("git")):
            self.assertIn("machine.x", self.atlas_in(self.home, "find", "zebra")[1])
            self.assertNotIn("machine.x", self.atlas_in(clone, "find", "zebra")[1])

    def test_a_public_project_does_not_get_the_list_of_projects(self):
        self.configure()
        self.connect("closed", "--accepts", "private")
        folder = self.connect("open", "--accepts", "public")
        code, _, err = self.atlas_in(folder, "notice", "post", "--to", "nosuch", "--text", "x")
        self.assertEqual((code, "closed" in err), (1, False), err)

    def test_usage_in_a_public_project_is_only_its_own(self):
        self.configure()
        folders = [self.connect("closed", "--accepts", "private"), self.connect("c", "--accepts", "public")]  # "c": also the first letter of the other
        for number, folder in enumerate(folders):
            log = self.home / ".claude" / "projects" / usage.encode(folder) / "s.jsonl"
            log.parent.mkdir(parents=True)
            log.write_text(json.dumps({"type": "assistant", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "message": {
                "id": f"m{number}", "model": f"claude-{folder.name}", "usage": {"input_tokens": 9000, "output_tokens": 1}, "content": []}}) + "\n")
        self.assertIn("closed", self.atlas("usage")[1])
        out = self.atlas_in(folders[1], "usage", "--write")[1]
        self.assertIn("| c |", out)
        self.assertNotIn("closed", out)
        self.assertFalse((core.reports_dir() / "usage.md").exists())

    def test_private_entry_in_the_shipped_kb_is_reported(self):
        self.configure()
        (config.local() / "kb" / "x.md").write_text("---\nid: a\nkind: lesson\ntitle: t\nscope: nope\nverified: x\nsource: s\n---\n")
        code, out, _ = self.atlas("check")
        self.assertEqual(code, 1)
        self.assertIn("scope 'nope'", out)


    def test_inventory_entry_is_a_valid_kb_entry(self):
        self.configure("owner=Sam")
        out = self.atlas("inventory", "--entry", "laptop")[1]
        (config.local() / "kb" / "machine.laptop.md").write_text(out)
        code, problems, _ = self.atlas("check")
        self.assertEqual(code, 0, problems)
        self.assertLessEqual(len(out.splitlines()), 40)


class Mail(AtlasCase):
    def message(self, to="demo", scope="public", body="hello"):
        path = self.home / f"20300101-0000-{scope}.md"
        path.write_text(MESSAGE.format(to=to, scope=scope, body=body))
        return path

    def test_scope_and_tokens_are_enforced(self):
        self.configure()
        folder = self.connect("demo", "--accepts", "public")
        self.assertEqual(self.atlas("send", "demo", self.message(scope="private"))[0], 1)
        self.assertEqual(self.atlas("send", "demo", self.message(body="ghp_" + "a" * 36))[0], 1)
        self.assertEqual(self.atlas("send", "demo", self.message())[0], 0)
        self.assertEqual(len(core.open_messages("demo", folder)), 1)
        hook = self.hook("inbox.py", json.dumps({"cwd": str(folder)}), "demo")
        self.assertIn("1 open message(s)", hook.stdout)
        (folder / ".claude/hub/outbox/a.md").write_text("inbox 20300101-0000-public.md: applied - done")
        self.assertEqual(core.open_messages("demo", folder), [])

    def test_collect_copies_each_message_once(self):
        self.configure()
        folder = self.connect()
        (folder / ".claude/hub/outbox/m.md").write_text(MESSAGE.format(to="hub", scope="public", body="x"))
        self.assertIn("1 new", self.atlas("collect")[1])
        self.assertIn("0 new", self.atlas("collect")[1])


class Budget(AtlasCase):
    def reading(self, used, elapsed_days, now):
        return usage.Reading(now, 10, now + 3600, used, now + (7 - elapsed_days) * usage.DAY)

    def test_pace(self):
        now = time.time()
        self.assertTrue(usage.plan_budget([self.reading(40, 3.5, now)], now).ok)
        self.assertIn("OVER PACE", usage.plan_budget([self.reading(70, 3.5, now)], now).verdict)
        self.assertIn("STOP", usage.plan_budget([self.reading(95, 6.9, now)], now).verdict)
        self.assertIsNone(usage.plan_budget([], now).ok)

    def test_unknown_blocks_only_in_plan_mode(self):
        self.configure("budget.mode=auto")
        self.assertTrue(usage.may_spend(usage.budget()))
        self.configure("budget.mode=plan")
        self.assertFalse(usage.may_spend(usage.budget()))

    def test_a_known_overrun_blocks(self):
        self.configure("budget.mode=auto")
        for ok in (True, False):
            self.assertIs(usage.may_spend(usage.Budget(ok, "x")), ok)

    def test_status_line_logs_a_reading(self):
        self.configure("budget.mode=auto")
        status = {"session_id": "s", "rate_limits": {"seven_day": {"used_percentage": 1, "resets_at": time.time() + usage.DAY * 6}}}
        result = self.hook("statusline.py", json.dumps(status), "hub")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(usage.budget().ok)


class BoardAndNotices(AtlasCase):
    def test_clash_is_refused_and_others_are_told(self):
        self.configure("modules.board=yes", "board.servers=one")
        self.connect("a")
        self.connect("b")
        self.assertEqual(self.atlas("board", "claim", "one", "--project", "a", "--gpus", "0")[0], 0)
        self.assertEqual(self.atlas("board", "claim", "one", "--project", "b", "--gpus", "0,1")[0], 2)
        self.assertEqual(self.atlas("board", "claim", "one", "--project", "b", "--gpus", "1")[0], 0)
        self.assertEqual(self.atlas("board", "claim", "two", "--project", "b")[0], 1)
        self.assertIn("one gpus 0 claimed", notices.read("b")[0]["text"])

    def test_expired_claims_go_away(self):
        self.configure()
        board.claim("s", "a", "all", 200, "x", now=100)
        self.assertEqual(board.active(now=300), [])

    def test_each_session_sees_a_notice_once(self):
        self.configure()
        notices.post("a", "all", "hello", scope="public")
        self.assertEqual(len(notices.read("b", "s1")), 1)
        self.assertEqual(notices.read("b", "s1"), [])
        self.assertEqual(len(notices.read("b", "s2")), 1)
        self.assertEqual(notices.read("a", "s3"), [])


    def test_a_project_acts_only_for_itself(self):
        self.configure("modules.board=yes")
        a, b = self.connect("a", "--accepts", "private"), self.connect("b", "--accepts", "private")
        self.assertEqual(self.atlas_in(b, "board", "claim", "one")[0], 0)
        inside = a / "sub"
        inside.mkdir()
        for args in (["notice", "post", "--from", "hub", "--text", "x"], ["notice", "read", "--project", "b"],
                     ["board", "release", "one", "--project", "b"], ["board", "claim", "two", "--project", "b"]):
            code, _, err = self.atlas_in(inside, *args)
            self.assertEqual(code, 1, args)
            self.assertIn("this is the project a", err)
        self.assertEqual(self.atlas_in(inside, "notice", "post", "--text", "x")[0], 0)
        self.assertIn("from a] x", self.atlas_in(b, "notice", "read")[1])
        self.assertEqual([c["project"] for c in board.active()], ["b"])
        self.assertEqual(self.atlas("board", "release", "one", "--project", "b")[0], 0)  # the hub may

    def test_private_text_does_not_reach_a_public_project(self):
        self.configure("modules.board=yes")
        self.connect("closed", "--accepts", "private")
        folder = self.connect("open", "--accepts", "public")
        post = ["notice", "post", "--from", "closed", "--text", "plan-x"]
        self.assertEqual(self.atlas(*post, "--to", "open")[0], 1)
        self.assertEqual(self.atlas(*post)[0], 0)
        self.atlas("board", "claim", "one", "--project", "closed", "--purpose", "plan-y")
        self.assertIn("plan-x", self.atlas("notice", "read", "--project", "hub")[1])
        for args in (["notice", "read"], ["board", "list"], ["board", "claim", "one"]):
            code, out, err = self.atlas_in(folder, *args)
            self.assertNotIn("plan-", out + err, args)
            self.assertIn("one", out + err, args)
        self.assertEqual(self.atlas(*post, "--to", "open", "--scope", "public")[0], 0)
        self.assertIn("plan-x", self.atlas_in(folder, "notice", "read")[1])

    def test_a_git_worktree_elsewhere_acts_for_its_project(self):
        self.configure("modules.board=yes")
        a = self.connect("a")
        self.connect("b")
        git(a, "worktree", "add", "-q", str(self.home / "elsewhere"))
        self.assertIn("this is the project a", self.atlas_in(self.home / "elsewhere", "board", "release", "one", "--project", "b")[2])

    def test_options_cannot_be_abbreviated(self):
        self.configure("modules.board=yes")
        self.connect("a")
        with self.assertRaises(SystemExit):
            self.atlas("board", "claim", "one", "--project", "a", "--forc")


class Tickets(AtlasCase):
    def test_closing_needs_evidence(self):
        self.configure()
        self.atlas("ticket", "new", "Something")
        self.assertEqual(self.atlas("ticket", "set", "T0001", "--status", "done")[0], 1)
        self.assertEqual(self.atlas("ticket", "set", "T0001", "--status", "done", "--note", "seen")[0], 0)
        self.assertIn("no tickets", self.atlas("ticket", "list")[1])


class Launcher(AtlasCase):
    def test_nothing_is_imported_from_the_current_folder(self):
        folder = self.home / "x"
        (folder / "atlas").mkdir(parents=True)
        for name in ("atlas/__init__.py", "atlas/cli.py", "json.py", "argparse.py", "run_atlas.py", "sitecustomize.py"):
            (folder / name).write_text("print('PROJECT CODE RAN')\n")
        for extra in ({}, {"PYTHONPATH": "."}, {"PYTHONPATH": str(folder)}, {"CDPATH": str(folder)}):
            result = subprocess.run([str(ROOT / "bin/atlas"), "--version"], cwd=folder, capture_output=True, text=True,
                                    env={**os.environ, **extra})
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "0.1.0\n", ""), extra)

    def test_a_link_to_the_launcher_works(self):
        link = self.home / "bin" / "atlas"
        link.symlink_to(ROOT / "bin/atlas")
        result = subprocess.run(["atlas", "--version"], cwd=self.home, capture_output=True, text=True)
        self.assertEqual(result.stdout, "0.1.0\n", result.stderr)


class Repository(unittest.TestCase):
    def test_no_allow_rule_covers_a_git_command_that_can_write_or_run(self):
        for path in ("templates/base/.claude/settings.json", ".claude/settings.json"):
            allowed = json.loads((ROOT / path).read_text())["permissions"]["allow"]
            # diff, log and show take --output=FILE, fetch takes --upload-pack=COMMAND
            self.assertEqual([r for r in allowed if r.startswith("Bash(git") and r not in (
                "Bash(git status:*)", "Bash(git rev-parse:*)", "Bash(git ls-files:*)")], [], path)

    def test_the_docs_name_real_files_and_commands(self):
        import re
        text = (ROOT / "docs" / "ABILITIES.md").read_text() + (ROOT / "README.md").read_text()
        for path in re.findall(r"`((?:hooks|templates|docs|kb)/[\w./-]+)`", text):
            self.assertTrue((ROOT / path).exists(), path)
        from atlas import cli
        known = set(next(a for a in cli.parser()._actions if a.choices and a.dest == "command").choices)
        everything = "\n".join(p.read_text() for p in [ROOT / "README.md", ROOT / "CLAUDE.md", *ROOT.glob("docs/*.md"),
                                                       *(ROOT / ".claude" / "skills").rglob("*.md"), *(ROOT / "templates").rglob("*.md")])
        used = set(re.findall(r"`(?:bin/|\.claude/tools/)?atlas(?:\.sh)? ([a-z][a-z-]*)", everything))
        self.assertEqual(used - known, set())


if __name__ == "__main__":
    unittest.main()
