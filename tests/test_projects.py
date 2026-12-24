import json
import plistlib
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, AtlasCase, git
from atlas import config, detect, guard, onboard, schedule


class Detect(AtlasCase):
    def test_remotes_lose_user_and_token(self):
        folder = self.repo()
        git(folder, "remote", "add", "origin", "https://someone:secret" + "@git.example.com/a/b.git")
        self.assertEqual(detect.remotes(folder), {"origin": "https://git.example.com/a/b.git"})

    def test_unknown_visibility_counts_as_public(self):
        folder = self.repo(files={"pyproject.toml": "[tool.pytest.ini_options]\n[tool.ruff]\n", "tests/test_a.py": ""})
        self.assertEqual(detect.project(folder, online=False)["accepts"], "private")
        git(folder, "remote", "add", "origin", "https://git.example.com/a/b.git")
        facts = detect.project(folder, online=False)
        self.assertEqual((facts["visibility"], facts["accepts"]), ("unknown", "public"))
        self.assertEqual((facts["test"], facts["lint"]), ("pytest -q", "ruff check ."))


class Onboard(AtlasCase):
    def test_preview_writes_nothing(self):
        self.configure()
        folder = self.repo()
        code, out, _ = self.atlas("onboard", folder, "--offline")
        self.assertEqual(code, 0)
        self.assertIn("Preview only", out)
        self.assertFalse((folder / ".claude").exists())
        self.assertFalse(list((config.local() / "projects").iterdir()))

    def test_every_template_and_tier_is_complete_and_invisible_to_git(self):
        self.configure()
        for template in onboard.template_names():
            for tier in "SML":
                name = f"{template}-{tier.lower()}"
                folder = self.connect(name, "--template", template, "--tier", tier)
                self.assertEqual(git(folder, "status", "--short"), "", name)
                for file in [p for p in folder.rglob("*") if p.is_file() and ".git" not in p.parts
                             and not p.name.startswith("review_page")]:  # these fill their own marks
                    self.assertIsNone(re.search(r"\{\{[A-Z_]+\}\}", file.read_text(errors="replace")), str(file))
                settings = json.loads((folder / ".claude/settings.json").read_text())
                for script in re.findall(r"\.claude/[\w./-]+\.(?:py|sh)", json.dumps(settings["hooks"])):
                    self.assertTrue((folder / script).is_file(), f"{name}: {script}")
        code, out, _ = self.atlas("drift")
        self.assertEqual(code, 0)
        for line in [l for l in out.splitlines() if l.startswith("| ")]:
            self.assertNotIn("| ✗ |", line)

    def test_existing_files_survive(self):
        self.configure()
        mine = {"CLAUDE.md": "# Mine\n", ".claude/settings.json": '{"model": "opus"}\n', "notes/NOTES.md": "old\n"}
        folder = self.connect("demo", "--tracked", files=mine)
        self.assertTrue((folder / "CLAUDE.md").read_text().startswith("# Mine\n"))
        self.assertIn(onboard.SNIPPET_BEGIN, (folder / "CLAUDE.md").read_text())
        self.assertEqual((folder / ".claude/settings.json").read_text(), mine[".claude/settings.json"])
        self.assertEqual((folder / "notes/NOTES.md").read_text(), "old\n")
        self.assertIn("session_start.sh", (folder / ".claude/settings.local.json").read_text())

    def test_second_time_changes_nothing(self):
        self.configure()
        folder = self.connect()
        before = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
        self.assertEqual(self.atlas("onboard", folder, "--offline", "--apply")[0], 0)
        after = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
        self.assertEqual([str(p) for p in after if after[p] != before.get(p)], [])

    def test_disconnect_restores_the_project(self):
        self.configure()
        mine = {"CLAUDE.md": "# Mine\n", ".claude/settings.json": '{"model": "opus"}\n'}
        folder = self.connect("demo", "--tracked", "--template", "research", "--tier", "L", files=mine)
        subprocess.run([".claude/tools/pre_push_scan.sh", "--install"], cwd=folder, check=True, capture_output=True)
        (folder / "notes/NOTES.md").write_text("my notes")
        self.assertEqual(self.atlas("disconnect", "demo")[0], 0)
        self.assertTrue((folder / ".claude/tools").exists())
        self.assertEqual(self.atlas("disconnect", "demo", "--apply")[0], 0)
        left = {str(p.relative_to(folder)) for p in folder.rglob("*") if ".git" not in p.parts}
        self.assertEqual(left, {"CLAUDE.md", ".claude", ".claude/settings.json", "notes", "notes/NOTES.md"})
        self.assertFalse((folder / ".git/hooks/pre-push").exists())
        self.assertEqual((folder / ".claude/settings.json").read_text(), mine[".claude/settings.json"])
        self.assertEqual((folder / "CLAUDE.md").read_text(), "# Mine\n")
        self.assertIn("unknown project", self.atlas("disconnect", "demo")[2])

    def test_disconnect_takes_the_sandbox_and_its_own_claude_md(self):
        self.configure()
        folder = self.connect("demo", "--template", "research", "--sandbox")
        self.assertIn("sandbox", (folder / ".claude/settings.local.json").read_text())
        self.atlas("disconnect", "demo", "--apply")
        self.assertEqual([str(p) for p in folder.rglob("*") if ".git" not in p.parts], [str(folder / "app.py")])

    def test_disconnect_names_what_your_changes_keep(self):
        self.configure()
        folder = self.connect("demo", "--sandbox")
        claude_md, local = folder / ".claude/CLAUDE.md", folder / ".claude/settings.local.json"
        claude_md.write_text(claude_md.read_text() + "mine\n")
        settings = json.loads(local.read_text())
        settings["sandbox"]["network"]["allowedDomains"].append("example.com")
        local.write_text(json.dumps(settings))
        out = self.atlas("disconnect", "demo", "--apply")[1]
        self.assertRegex(out, r"still name tools that go: \d+")
        self.assertIn("keep    the sandbox", out)
        self.assertEqual(list(json.loads(local.read_text())), ["sandbox"])
        self.assertTrue(claude_md.read_text().endswith("mine\n"))

    def test_preview_says_append_for_your_claude_md(self):
        self.configure()
        out = self.atlas("onboard", self.repo(files={"CLAUDE.md": "# Mine\n"}), "--offline", "--tracked")[1]
        self.assertIn("append  CLAUDE.md", out)
        self.assertNotIn("write   CLAUDE.md", out)
        self.assertIn("block is added at its end", out)

    def test_a_folder_of_repositories_is_refused(self):
        self.configure()
        self.repo("one")
        code, _, err = self.atlas("onboard", self.code, "--offline")
        self.assertEqual(code, 1)
        self.assertIn("folder with repositories in it (one", err)

    def test_gaps_are_listed_after_onboarding(self):
        self.configure()
        out = self.atlas("onboard", self.repo("a"), "--offline", "--apply")[1]
        self.assertRegex(out, r"CLAUDE\.md:\d+: TODO: one or two sentences")
        out = self.atlas("onboard", self.repo("b"), "--offline", "--apply", "--mission", "M", "--test", "make t")[1]
        self.assertNotIn("TODO", out)

    def test_other_private_projects_are_closed(self):
        self.configure()
        first, public = self.connect("first"), self.connect("open", "--accepts", "public")
        second = self.repo("second")
        out = self.atlas("onboard", second, "--offline", "--apply", "--sandbox")[1]
        self.assertIn("may still read this one: first, open", out)
        settings = json.loads((second / ".claude/settings.local.json").read_text())
        self.assertEqual(settings["permissions"]["deny"], ["Read(~/code/first/**)"])
        self.assertIn(str(first), settings["sandbox"]["filesystem"]["denyRead"])
        self.atlas("onboard", first, "--offline", "--apply")
        self.assertIn("Read(~/code/second/**)", (first / ".claude/settings.local.json").read_text())
        self.assertNotIn("open", json.dumps(settings["permissions"]))
        self.atlas("disconnect", "second", "--apply")
        self.assertFalse((second / ".claude").exists())
        self.assertTrue(public.is_dir())

    def test_records_of_the_first_version_still_work(self):
        self.configure()
        folder = self.connect()
        path = onboard._record_path("demo")
        path.write_text(json.dumps(json.loads(path.read_text())["files"]))
        self.assertEqual(self.atlas("onboard", folder, "--offline", "--apply")[0], 0)
        path.write_text(json.dumps(json.loads(path.read_text())["files"]))
        self.assertEqual(self.atlas("disconnect", "demo", "--apply")[0], 0)
        self.assertFalse((folder / ".claude").exists())

    def test_disconnect_opens_the_folder_for_the_others_again(self):
        self.configure()
        gone, stays = self.connect("gone"), self.connect("stays")
        other = self.connect("other", "--sandbox")
        local = other / ".claude/settings.local.json"
        preview = self.atlas("disconnect", "gone")[1]
        self.assertIn(f"rewrite {local} (without the rule against reading gone)", preview)
        self.assertIn("code/gone/", local.read_text())
        self.atlas("disconnect", "gone", "--apply")
        self.assertNotIn(str(gone), local.read_text())
        self.assertNotIn("code/gone/", local.read_text())
        self.assertIn("Read(~/code/stays/**)", local.read_text())
        self.assertIn(str(stays), local.read_text())
        self.atlas("disconnect", "other", "--apply")
        self.assertFalse((other / ".claude").exists())

    def test_your_own_identical_rule_survives(self):
        self.configure()
        first = self.connect("first")
        mine = {"permissions": {"deny": ["Read(~/code/first/**)"]}}
        second = self.repo("second")
        (second / ".claude").mkdir()
        local = second / ".claude/settings.local.json"
        local.write_text(json.dumps(mine))
        for _ in range(2):
            self.atlas("onboard", second, "--offline", "--apply")
        self.assertNotIn("may still read", self.atlas("onboard", first, "--offline")[1])
        self.atlas("disconnect", "first", "--apply")
        self.assertEqual(json.loads(local.read_text())["permissions"], mine["permissions"])
        self.atlas("disconnect", "second", "--apply")
        self.assertEqual(json.loads(local.read_text()), mine)

    def test_glob_characters_in_a_folder_name_are_escaped(self):
        self.assertEqual(guard.pattern(self.home / "a[1]*"), r"~/a\[1\]\*/**")
        self.assertEqual(guard.pattern(self.home / "q?x"), "~/q?x/**")  # Claude Code does not match an escaped one

    def test_a_backslash_in_a_folder_name_is_reported(self):
        self.configure()
        folder = self.repo("k\\z")
        self.assertIn("NOT protected", self.atlas("onboard", folder, "--offline", "--apply", "--id", "kz")[1])
        self.assertIn("NOT protected", self.atlas("onboard", self.repo("b"), "--offline")[1])

    def test_disconnect_leaves_deleted_rules_deleted(self):
        self.configure()
        for name in ("aa", "bb"):
            self.connect(name)
        local = self.connect("cc") / ".claude/settings.local.json"
        settings = json.loads(local.read_text())
        settings["permissions"]["deny"].remove("Read(~/code/bb/**)")
        local.write_text(json.dumps(settings))
        self.atlas("disconnect", "aa", "--apply")
        self.assertNotIn("Read(", local.read_text())

    def test_a_broken_settings_file_stops_only_its_own_project(self):
        self.configure()
        first, broken = self.connect("aa"), self.connect("bb")
        self.atlas("onboard", first, "--offline", "--apply")
        for text in ("{ not json", "[]", '{"permissions": null}'):
            (broken / ".claude/settings.local.json").write_text(text)
            code, out, err = self.atlas("onboard", self.repo(f"c{len(text)}"), "--offline", "--apply")
            self.assertEqual(code, 0, err)
            self.assertIn("could not check whether bb", out)
        code, out, err = self.atlas("disconnect", "aa", "--apply")
        self.assertEqual(code, 0, err)
        self.assertIn("remove the rule Read(~/code/aa/**) yourself", out)
        self.assertEqual((broken / ".claude/settings.local.json").read_text(), '{"permissions": null}')

    def test_disconnect_by_a_moved_atlas_takes_the_old_hooks(self):
        self.configure()
        folder = self.connect()
        local, marker = folder / ".claude/settings.local.json", folder / ".claude/atlas-path"
        home = marker.read_text().strip()
        old = "/old/ätlas"
        local.write_text(local.read_text().replace(f"{home}/hooks/", f"{old}/hooks/"))
        marker.write_text(f"{old}\n")
        self.atlas("disconnect", "demo", "--apply")
        self.assertFalse(local.exists())

    def test_preferences_are_written_only_with_a_prompt(self):
        rules = json.loads((ROOT / "templates/base/.claude/settings.json").read_text())["permissions"]
        self.assertFalse([r for r in rules["allow"] if "preferences" in r])
        self.assertIn("Edit(/.claude/preferences/**)", rules["ask"])

    def test_your_own_status_line_stays(self):
        self.configure()
        (self.home / ".claude/settings.json").write_text('{"statusLine": {"type": "command", "command": "true"}}')
        self.assertNotIn("statusLine", (self.connect() / ".claude/settings.local.json").read_text())

    def test_preferences_are_imported_and_stay_out_of_git(self):
        self.configure()
        for name, args, claude_md in (("a", [], ".claude/CLAUDE.md"), ("b", ["--tracked"], "CLAUDE.md")):
            folder = self.connect(name, *args)
            text = (folder / claude_md).read_text()
            target = re.search(r"@(\S*preferences/INDEX\.md)", text)[1]
            self.assertTrue(((folder / claude_md).parent / target).is_file(), name)
            self.assertEqual(git(folder, "check-ignore", ".claude/preferences/x.md").strip(), ".claude/preferences/x.md")

    def test_session_check_reports_ci(self):
        self.configure()
        folder = self.connect("demo", "--tier", "M", files={".github/workflows/t.yml": "on: push\n"})
        gh = self.home / "bin" / "gh"
        for answer, expected in (("RED: tests", "CI on main: RED: tests. Red CI first"), ("ok", "CI on main: ok"), ("", "")):
            gh.write_text(f"#!/bin/sh\necho '{answer}'\n")
            gh.chmod(0o755)
            out = subprocess.run(["bash", ".claude/tools/session_check.sh"], cwd=folder, capture_output=True, text=True).stdout
            self.assertIn(expected, out)
            self.assertEqual("CI" in out, bool(answer), out)
        gh.write_text("#!/bin/sh\nexit 1\n")
        out = subprocess.run(["bash", ".claude/tools/session_check.sh"], cwd=folder, capture_output=True, text=True).stdout
        self.assertIn("CI: unknown", out)

    @unittest.skipUnless(shutil.which("jq"), "needs jq")
    def test_ci_filter_judges_only_the_newest_commit(self):
        script = (ROOT / "templates/base/.claude/tools/session_check.sh").read_text()
        rule = re.search(r"failed='(.*?)'", script, re.S)[1]
        run = lambda sha, conclusion, name="t": {"headSha": sha, "status": "completed" if conclusion else "queued",  # noqa: E731
                                                 "conclusion": conclusion, "workflowName": name}
        for runs, expected in (([], "none"), ([run("2", "success"), run("1", "failure")], "ok"),
                               ([run("2", "success"), run("2", "failure", "lint")], "RED: lint"), ([run("2", "")], "running")):
            out = subprocess.run(["jq", "-r", rule], input=json.dumps(runs), capture_output=True, text=True)
            self.assertEqual(out.stdout.strip(), expected, out.stderr)

    def test_dispatch_on_a_registered_project_is_not_silently_ignored(self):
        self.configure()
        folder = self.connect()
        self.assertIn("NOT changed", self.atlas("onboard", folder, "--offline", "--apply", "--dispatch", "allowed")[1])

    def test_installed_hook_commands_run_and_follow_a_moved_atlas(self):
        self.configure()
        folder = self.connect("demo", "--tier", "L")
        local = folder / ".claude/settings.local.json"
        text = local.read_text()
        settings = json.loads(text)
        commands = [h["command"] for groups in settings["hooks"].values() for g in groups for h in g["hooks"]]
        for command in [*commands, settings["statusLine"]["command"]]:
            result = subprocess.run(["sh", "-c", command], input='{"session_id": "s"}', capture_output=True, text=True, cwd=folder)
            self.assertEqual((result.returncode, result.stderr), (0, ""), command)
        home = (folder / ".claude/atlas-path").read_text().strip()
        local.write_text(text.replace(f"{home}/hooks/", "/old/atlas/hooks/"))
        (folder / ".claude/atlas-path").write_text("/old/atlas\n")
        self.atlas("onboard", folder, "--offline", "--apply", "--tier", "L")
        self.assertEqual(local.read_text(), text)

    def test_hooks_are_silent_when_atlas_is_gone(self):
        with mock.patch.object(config, "main_checkout", lambda: Path("/nonexistent")):
            command = onboard._command("context_nudge.py")
        result = subprocess.run(["sh", "-c", command], input="{}", capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_session_start_hook_prints_the_handover(self):
        self.configure()
        folder = self.connect("demo", "--tier", "L")
        (folder / "notes/HANDOVER.md").write_text("next: do it")
        result = subprocess.run(["bash", ".claude/hooks/session_start.sh"], cwd=folder, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn("next: do it", result.stdout)
        self.assertIn("Git: branch main", result.stdout)

    def test_project_wrapper_finds_atlas(self):
        self.configure()
        folder = self.connect()
        (folder / ".claude/atlas-path").write_text(f"{ROOT}\n")
        result = subprocess.run([".claude/tools/atlas.sh", "find", "hooks"], cwd=folder, capture_output=True, text=True)
        self.assertIn("lesson.hooked-rules-hold", result.stdout, result.stderr)


class Sessions(AtlasCase):
    def calls(self):
        log = self.home / "claude-calls.log"
        return log.read_text() if log.exists() else ""

    def test_registry_decides_about_spawning(self):
        self.configure()
        self.connect("no")
        self.assertEqual(self.atlas("spawn", "no", "--name", "x", "--prompt", "hi")[0], 1)
        self.assertNotIn("--bg", self.calls())
        folder = self.connect("yes", "--dispatch", "allowed")
        self.assertEqual(self.atlas("spawn", "yes", "--name", "x", "--prompt", "hi", "--dry-run")[0], 0)
        self.assertNotIn("--bg", self.calls())
        self.assertEqual(self.atlas("spawn", "yes", "--name", "x", "--prompt", "hi")[0], 0)
        self.assertIn(f"{folder} :: --bg --name x --model sonnet hi", self.calls())

    def test_budget_refuses(self):
        self.configure("budget.mode=plan")
        self.connect("yes", "--dispatch", "allowed")
        self.assertEqual(self.atlas("spawn", "yes", "--name", "x", "--prompt", "hi")[0], 2)

    def test_to_command(self):
        self.configure()
        self.connect("yes", "--dispatch", "allowed")
        self.connect("no")
        for args, expected in (("yes --dry do it", "Dry run"), ("no do it", "does not allow"), ("zzz", "Projects: no, yes")):
            result = self.hook("send_to_project.py", json.dumps({"command_name": "to", "command_args": args}))
            self.assertIn(expected, json.loads(result.stdout)["reason"])
        self.assertEqual(self.calls(), "")


class Schedule(AtlasCase):
    def setUp(self):
        super().setUp()
        here = mock.patch.object(config, "main_checkout", lambda: ROOT)  # in a git worktree it is another version of Atlas
        here.start()
        self.addCleanup(here.stop)

    def test_plans_for_all_schedulers(self):
        self.configure(*(f"modules.{m}=yes" for m in ("watchdog", "weekly_review", "remote_control")))
        for job in schedule.jobs():
            plist = plistlib.loads(next(iter(schedule.plan(job, "launchd").files.values())))
            self.assertEqual(plist["Label"], f"atlas.{job}")
            units = "\n".join(c.decode() for c in schedule.plan(job, "systemd").files.values())
            self.assertIn("ExecStart=", units)
            self.assertTrue(schedule.plan(job, "cron").cron_line.endswith(f"# atlas:{job}"))
        self.assertIn("OnUnitActiveSec=15min", "\n".join(c.decode() for c in schedule.plan("watchdog", "systemd").files.values()))
        self.assertTrue(schedule.plan("weekly-review", "cron").cron_line.startswith("7 15 * * 0 "))
        self.assertFalse((self.home / "Library").exists())

    def test_jobs_import_nothing_from_their_folder(self):
        self.configure("modules.watchdog=yes")
        (self.home / "json.py").write_text("raise SystemExit('HOME CODE RAN')")
        command = next(iter(schedule.plan("watchdog", "launchd").files.values()))
        arguments = plistlib.loads(command)["ProgramArguments"]
        arguments = arguments[next(i for i, a in enumerate(arguments) if "python" in a.lower()):]
        result = subprocess.run([*arguments, "--dry-run"], cwd=self.home, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_cron_line_runs(self):
        self.configure("modules.watchdog=yes")
        line = schedule.plan("watchdog", "cron").cron_line
        command = line.split(" ", 5)[5].rsplit(" >> ", 1)[0]
        result = subprocess.run(["sh", "-c", command], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((config.local() / "state/watchdog.json").is_file())


class ResearchTools(AtlasCase):
    TOOLS = ROOT / "templates/research/.claude/tools"

    def test_queue_runs_each_line_once_and_records_failures(self):
        queue = self.home / "q" / "a.queue"
        queue.parent.mkdir()
        queue.write_text("# comment\none echo hello\ntwo exit 3\n")
        for _ in range(2):
            subprocess.run(["bash", str(self.TOOLS / "run_queue.sh"), str(queue)], check=True, capture_output=True, timeout=60)
        events = (queue.parent / "events.txt").read_text()
        self.assertEqual(events.count("start one"), 1)
        self.assertIn("end two exit 3", events)
        self.assertEqual((queue.parent / "logs/one.log").read_text(), "hello\n")
        watch = subprocess.run(["bash", str(self.TOOLS / "watch_queues.sh"), "5", f"local:{queue.parent}"], capture_output=True, text=True, timeout=60)
        self.assertIn("ALL DONE", watch.stdout)
        self.assertIn("failed=1", watch.stdout)

    def test_decisions_need_an_ablation(self):
        self.configure()
        folder = self.connect("demo", "--template", "research")
        check = [sys.executable, str(folder / ".claude/tools/check_decisions.py")]
        self.assertEqual(subprocess.run(check).returncode, 0)
        notes = folder / "notes/NOTES.md"
        notes.write_text(notes.read_text().replace("## Experiments", "| 2030-01-01 | x | y | z | |\n\n## Experiments"))
        self.assertEqual(subprocess.run(check, capture_output=True).returncode, 2)

    def test_live_code(self):
        folder = self.repo(files={"main.py": "import src.used\n", "src/__init__.py": "", "src/used.py": "", "src/dead.py": ""})
        tools = folder / ".claude" / "tools"
        tools.mkdir(parents=True)
        (tools / "live_code.py").write_text((self.TOOLS / "live_code.py").read_text())
        out = subprocess.run([sys.executable, str(tools / "live_code.py"), "main.py"], cwd=folder, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("dead.py", out.stdout)

    def test_shell_scripts_parse(self):
        for script in [*(ROOT / "templates").rglob("*.sh"), ROOT / "bin/atlas"]:
            self.assertEqual(subprocess.run(["bash", "-n", str(script)]).returncode, 0, str(script))
            self.assertTrue(script.stat().st_mode & 0o100, f"{script} is not executable")


if __name__ == "__main__":
    unittest.main()
