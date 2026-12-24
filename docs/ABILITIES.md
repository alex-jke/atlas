# Abilities

*ported*: always there. *optional*: a module, off until you turn it on. *template*: comes with a project's harness.

| ability | status | where |
|---|---|---|
| Setup: detect the machine, ask for the rest, re-runnable | ported | `atlas setup`, skill `setup` |
| Project registry; finds repositories | ported | `atlas projects`, `atlas status` |
| Onboarding: remotes, branch, tests, lint, CI, visibility, tier | ported | `atlas onboard`, skill `onboard-project` |
| Undo an onboarding | ported | `atlas disconnect` |
| Knowledge base with search | ported | `kb/`, `atlas find`, `atlas show` |
| Machine facts, also as a finished kb entry | ported | `atlas inventory`, `atlas inventory --entry NAME` |
| Hub sessions cannot edit project files (deny rules, kept up to date) | ported | `atlas setup`, `atlas onboard` |
| Projects cannot read other private projects (deny rules, also in the sandbox) | ported | `atlas onboard` |
| Setup names settings that would fail at first use | ported | `atlas setup` |
| Mail between projects and the hub, with scope check | ported | `atlas collect`, `send`, `inbox`; skills `curate`, `hub` |
| Drift report: which project follows which practice, stale copied facts | ported | `atlas drift` |
| Handover check, archive, no stale open items | ported | `atlas check` |
| Tickets and desk (what waits for you) | ported | `atlas ticket`, `local/reports/desk.md` |
| Sessions: list, start, read, clear with handover, stop | ported | `atlas sessions`, `spawn`, `logs`, `clear`, `stop` |
| `/to PROJECT text` without a model call | ported | `hooks/send_to_project.py` |
| Usage by project, agent, model; what fills the context | ported | `atlas usage` |
| Budget pacing (plan limits or a weekly amount) | ported | `atlas budget`, status line |
| Hint to hand over when the context is large | ported | `hooks/context_nudge.py` |
| Guard against "answer this, then /clear" | ported | `hooks/clear_question_guard.py` |
| Notices between projects, private text only to projects that accept it | ported | `atlas notice`, hook |
| Private-string scan, pre-push hook | ported | `atlas scan`, `pre_push_scan.sh` |
| Markdown to a tabbed page | ported | `atlas page` (needs pandoc) |
| One feedback question after a week | ported | README, "One question" |
| Reminder to delegate long stretches | ported, not wired | `hooks/delegation_counter.py`; the benefit is unproven, so register it yourself |
| Second model (Gemini through `agy`, Ollama, any command) | optional | `second_model`, `atlas ask` |
| Board for shared servers and GPUs | optional | `board`, `atlas board` |
| Away mode: refuse prompts and questions for some hours, log them, end by itself | optional | `away`, `atlas away` |
| Watchdog: waiting sessions, questions, clearing big idle sessions | optional | `watchdog` |
| Notifications: desktop, ntfy (phone), own command | optional | `notify.method` |
| Remote Control entry point into the hub | optional | `remote_control` |
| Weekly review | optional | `weekly_review` |
| Outgoing updates (email, page) with a review window | optional | `updates`; you provide the command that delivers |
| Local overview page | optional | `overview`, `atlas overview` |
| Recurring jobs: launchd, systemd user timers, cron | optional | `atlas schedule` |
| Reviewer, supervisor, verifier, worker, messenger agents | template | `templates/base` |
| Harness review, autonomous block, review pages | template | `templates/base` |
| Session check: git against the remote, CI (GitHub Actions, "red CI first"), budget, claims | template, tiers M and L | `templates/base` |
| Preferences: one fact per file, index imported into every session, never in git | template | `templates/base/.claude/preferences/INDEX.md` |
| Rules for timers, decisions on one page, accepted ideas, briefs without approvals | template | `templates/base/CLAUDE.md` |
| Earlier automatic compaction (`autoCompactWindow`) | template | `templates/base/.claude/settings.json` |
| Domain and theory experts, experiment protocol, literature cache | template | `templates/research` |
| Fork changes, server sync, messages to teammates | template | `templates/research` |
| Run queue, watcher, making room on shared GPUs | template | `templates/research` |
| Snapshot of experiment-tracker runs, ablation check, live-code report | template | `templates/research` |
| Claude Code's Bash sandbox with narrow rules | template, **off unless you ask for it** | `atlas onboard --sandbox` |

## Not included

- Starting experiments or other costly jobs without a person's approval.
- Coding agents of other vendors with access to your files; `atlas ask` gives a second model text only.
- Collecting usage or health from remote servers; `watch_queues.sh` covers runs.
- Delivering mail itself: the module `updates` calls a command of yours.
