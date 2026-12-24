# Design

**One hub, independent projects.** The hub knows machines, projects and lessons. Each project keeps its own CLAUDE.md, permissions,
sandbox and hooks, and decides what it adopts. The hub writes into a project twice: at onboarding, after a preview, and into its
inbox. Deny rules in the hub's own settings hold its sessions to that. `atlas disconnect` also takes back,
after a preview, the rules it once added about that project to the settings of others. If you delete Atlas, the projects go on working.

**Files, not a service.** Everything is Markdown, JSON or CSV. The search index is rebuilt from the files. Python's standard library
and git are enough; there is nothing to install or to keep running unless you turn on a module with a scheduled job.

**Personal data in one place.** `local/` holds configuration, registry, own knowledge, mail and reports; git ignores it. You can move
it (`ATLAS_LOCAL`), for example into a private repository of your own. `~/.cache/atlas` (`ATLAS_CACHE`) holds what sandboxed projects must be
able to write: usage readings, the board, notices.

**Detect, then ask.** Operating system, scheduler, notifier, tools, plan, remotes, tests and visibility are detected. What stays
unknown gets the careful answer: a repository that cannot be shown to be private counts as public.

**No assumption about the plan.** Plans with limits report them in the status line; Atlas logs the readings and compares used
with elapsed percent. Without such readings it says "unknown" and does not block, or it paces a weekly amount in USD that you set.

**Tiers.** S: a small project of one person: rules, notes, handover, scan before push. M: regular work: also session check, reviewer,
worker, harness review, review page. L: long-lived, several people or unattended work: also supervisor, verifier, messenger, autonomous
blocks. The research template adds experts, the experiment protocol, literature, forks, servers and queues.

**Rules that must hold are hooks.** Prose in a CLAUDE.md is followed less as the context grows, so the important ones are permission
rules, hooks and checks in the command line tool.

| what | where |
|---|---|
| command line tool | `bin/atlas`, `atlas/` |
| hooks of the hub and the projects | `hooks/` |
| shipped knowledge | `kb/` |
| what a project gets | `templates/base/`, `templates/research/` |
| skills of the hub | `.claude/skills/` |
| your data | `local/` |
