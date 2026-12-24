---
name: onboard-project
description: Connect a project to Atlas - detect its remotes, language, tests and visibility, choose template and tier, preview, then add the harness files. Use when the user wants a project connected or a new project set up.
---

# Connect a project

1. A new project: create the folder and `git init` first, with the user's OK. No remote repository is created here.
2. `bin/atlas detect PATH` and read the README and an existing CLAUDE.md. Remotes, default branch, tests, lint, CI, visibility
   and size are detected. Ask only what is missing or doubtful, in one round:
   - mission in one sentence (`--mission`); the test command (`--test`), if none was found or it does not run
   - template: `base`, or `research` for experiments, papers and shared GPUs
   - tier: S (small, alone), M (regular work), L (long-lived, several people or unattended work)
   - may the hub start sessions there (`--dispatch never|ask|allowed`)? `ask` is the default
   - may private notes reach it (`--accepts`)? Never `private` when any of its repositories is public
   - are the harness files committed for the team (`--tracked`) or local only (default)?
   - Claude Code's Bash sandbox (`--sandbox`): off unless chosen; fewer prompts, but tools that need other folders or hosts must be
     allowed first
3. Run `bin/atlas onboard PATH ...` without `--apply`. Show the user the list: what is written, what is kept, the notes. Existing files
   are never overwritten.
4. After their yes, the same command with `--apply`.
5. The hub edits no project files, also not now: deny rules refuse it. What the command lists as gaps, and for `research` the
   expert's field in `.claude/agents/domain-expert.md`, is the first task of the project's own session: give the user the text to
   paste there. Same for `.claude/tools/pre_push_scan.sh --install`.
   If the preview names connected projects that may still read this one, offer to run `onboard --apply` for them again.
6. `bin/atlas check`, `bin/atlas status`. Tell the user to start a new session in the project, so that the hooks load.

To disconnect: `bin/atlas disconnect ID`, show the list, then `--apply` after a yes. Files the user changed stay.
