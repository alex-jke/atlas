# File formats

Every kb entry, project entry, message and ticket is a Markdown file with a small header:

```
---
key: value
list_key: [a, b, c]
---
Body in Markdown.
```

Only `key: value` lines and one-line `[a, b]` lists are understood. Quote values that start with `[`. `bin/atlas check` validates
everything.

## kb entries: `kb/` (shipped, public) and `local/kb/` (yours, never in git)

| field | required | values |
|---|---|---|
| `id` | yes | unique, `kind.slug`, e.g. `machine.laptop`, `lesson.hooked-rules-hold` |
| `kind` | yes | machine, device, account, tool, constraint, lesson, practice |
| `title` | yes | one line |
| `scope` | yes | `public` (may stand in a public repository) or `private` |
| `verified` | yes | `YYYY-MM-DD` or `unverified` |
| `source` | yes | command, file, project or person it comes from |
| `owner` | machine, device, account | whose it is |
| `status` | practice | proposed, trial, adopted, retired |
| `tiers` | practice | list of S, M, L: which projects are expected to follow it |
| `detect` | no | regular expression that finds the practice in a project's CLAUDE.md or `.claude/` (for `atlas drift`) |
| `outdated` | no | strings that show a stale copy of this fact when found in a CLAUDE.md |
| `confidence` | no | tested, reported, untested |
| `conflict` | no | `yes` while two sources disagree; the body says which |
| `tags` | no | list |

At most 40 lines, one fact, lesson or practice per file.

## Projects: `local/projects/<id>.md`

Written by `atlas onboard`; edit it by hand to change what the hub may do.

| field | values |
|---|---|
| `path` | absolute, `~/...`, or relative to your projects folder |
| `tier` | S, M, L |
| `status` | active, paused, done |
| `accepts` | `public`: only public messages may reach it; `private`: everything but secrets |
| `dispatch` | `never`, `ask` (the hub proposes the command), `allowed` |
| `dispatch_tasks` | with `allowed`: `session` (start sessions), `clear` (hand over and restart idle ones). `--dispatch allowed` writes only `session`; add `clear` by hand |
| `handover` | optional path of the handover file; default `notes/HANDOVER.md` |
| `onboarded` | yes, no |

## Messages: `<project>/.claude/hub/{inbox,outbox}/`

File name `YYYYMMDD-HHMM-<slug>.md`. Fields: `from`, `to` (a project id, `hub` or `all`), `type` (fact, lesson, harness-result,
question, answer, task, proposal, human-step), `title`, `scope`, `date`. Body: at most 25 lines, with the evidence.

An inbox message stays open until an outbox message holds the line
`inbox <exact file name>: applied|declined|later - reason`.

## Hub handover: `local/reports/HANDOVER.md`

At most 4096 bytes, rewritten each time. Sections `## State`, `## Timers`, `## Open`. Each open item is one line:
`- item | check: how to see whether it is done | as of YYYY-MM-DD HH:MM`.
