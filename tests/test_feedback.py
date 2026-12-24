import datetime
import json
import unittest

from support import ROOT, AtlasCase
from atlas import feedback

DAY0 = datetime.date(2030, 1, 1)
TERMINAL = {"CLAUDE_CODE_ENTRYPOINT": "cli"}


def day(n):
    return DAY0 + datetime.timedelta(days=n)


class Feedback(AtlasCase):
    def start(self, *assignments):
        self.configure(*assignments)
        feedback._save({"installed": DAY0.isoformat()})

    def test_asks_only_after_seven_days_and_only_once(self):
        self.start()
        self.assertEqual(feedback.due(TERMINAL, day(0)), "")
        self.assertEqual(feedback.due(TERMINAL, day(6)), "")
        self.assertIn("Do you like Atlas?", feedback.due(TERMINAL, day(7)))
        self.assertEqual(feedback.due(TERMINAL, day(7)), "")
        self.assertEqual(feedback.due(TERMINAL, day(400)), "")

    def test_not_after_an_answer(self):
        self.start()
        self.assertEqual(self.atlas("feedback", "no")[0], 0)
        self.assertEqual(feedback.due(TERMINAL, day(30)), "")

    def test_only_in_interactive_sessions(self):
        self.start()
        for env in ({}, {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}, {**TERMINAL, "CLAUDE_JOB_DIR": "/x"},
                    {**TERMINAL, "CLAUDE_CODE_SESSION_ATTENDED": "0"}):
            self.assertEqual(feedback.due(env, day(30)), "", env)
        self.assertTrue(feedback.due(TERMINAL, day(30)), "a silent session must not use up the question")

    def test_can_be_turned_off(self):
        self.start("feedback.ask=no")
        self.assertEqual(feedback.due(TERMINAL, day(30)), "")

    def test_setup_again_keeps_the_first_date(self):
        self.start()
        self.configure()
        self.assertEqual(feedback._load()["installed"], DAY0.isoformat())

    def test_star_is_a_second_question_and_needs_a_configured_repository(self):
        self.assertNotIn("star", feedback._instructions(""))
        self.assertNotIn("star", feedback._instructions("a/b; rm"))
        text = feedback._instructions("someone/atlas")
        self.assertIn("Only after a yes, ask separately", text)
        self.assertIn("gh api -X PUT user/starred/someone/atlas", text)

    def test_hook_prints_the_question_once(self):
        self.configure()
        feedback._save({"installed": "2020-01-01"})
        first, second = (self.hook("hub_start.py", "{}", env=TERMINAL) for _ in range(2))
        self.assertIn("Do you like Atlas?", first.stdout)
        self.assertNotIn("Do you like Atlas?", second.stdout)

    def test_no_settings_file_allows_starring(self):
        files = [p for p in ROOT.rglob("*.json") if "local" not in p.relative_to(ROOT).parts and ".claude/worktrees" not in str(p.relative_to(ROOT))]
        self.assertTrue(files)
        for file in files:
            data = json.loads(file.read_text())
            for settings in (data, data.get("settings", {})):
                for rule in settings.get("permissions", {}).get("allow", []) if isinstance(settings, dict) else []:
                    self.assertNotRegex(rule, r"starred|Bash\(gh|Bash\(\*|^Bash$", f"{file}: {rule}")


if __name__ == "__main__":
    unittest.main()
