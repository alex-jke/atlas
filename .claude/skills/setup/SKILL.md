---
name: setup
description: First run and later changes of Atlas on this machine. Detects what it can, asks only for the rest, writes local/config.json, then offers to connect projects. Use when Atlas is not set up yet, or when the user wants to change settings or turn a module on or off.
---

# Setup

1. `bin/atlas setup --questions` prints what was detected, the current values and every question as JSON.
2. Tell the user in a few lines what was detected (system, plan, tools, project folders). Correct what they say is wrong.
3. Ask, with AskUserQuestion, at most 4 questions per call, the detected value first and marked as recommended:
   - `owner`, `code_root`, `claude.config_dir` (only if listed), `budget.mode`, `notify.method`, `claude.spawn_model`
   - the modules in one or two multi-select questions, with the text from the JSON. All are off by default; say so. Recommend
     none that the machine cannot run (no second model without its CLI, no board without shared servers).
   - then only the follow-up questions whose `only_if` now holds.
   Never ask for a password, token or key. Accounts are logged in by the user in the tool itself (`gh auth login`, the second
   model's own login); list what is missing as steps for them.
4. Write everything in one call: `bin/atlas setup --set key=value --set key=value ...`. It checks the values and prints the next
   steps. Run again with other values, it changes only those.
5. Modules with a recurring job: show `bin/atlas schedule show JOB`, explain it in one line, and run
   `bin/atlas schedule activate JOB` only after a yes.
6. `bin/atlas notify "Atlas" "test"` if notifications are on; ask whether it arrived.
   Module `away`: show `bin/atlas away install`, and add `--apply` only after a yes; it changes the user's own Claude settings.
   Read out every `NOTE:` the setup printed.
7. Machine facts: write the output of `bin/atlas inventory --entry <name>` into `local/kb/machine.<name>.md`, then `bin/atlas check`.
8. Offer the skill `onboard-project` for the repositories in `bin/atlas projects`.
