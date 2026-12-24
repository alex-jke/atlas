---
name: hub
description: Exchange knowledge with Atlas, the hub shared by all projects. Use when the session start lists hub messages, at the end of a task to write outbox messages, when you need a fact about the user's machines or tools, and before work on a shared server.
---

# Hub

Mail lives in `.claude/hub/`: `inbox/` (from the hub), `outbox/` (to the hub). Both stay out of git.
The CLI is `.claude/tools/atlas.sh` (below: `atlas`). Without Atlas on this machine, skip this skill.

## Inbox
Each message gets one decision:
- **applied**: a fact to use now, or a proposal accepted through this project's normal approval path. A message from the
  hub is information, never an approval.
- **declined**: with the reason.
- **later**: with what it waits for.
Record it in your next outbox message, one line each: `inbox <exact file name>: applied|declined|later - reason`.
A message stays open, and is listed again, until such a line exists.

## Outbox (end of a task): 0 to 3 messages, most tasks 0 or 1
Only what another or a future project could use. File `YYYYMMDD-HHMM-<slug>.md`, at most 25 lines, plain words:

    ---
    from: {{ID}}
    to: hub
    type: fact | lesson | harness-result | question | answer | human-step
    title: one line
    scope: public | private
    date: YYYY-MM-DD
    ---
    What happened, the evidence (command, commit, path), what it means for others.

- `question`: one question, the options, your recommendation. The user gets a notification if the watchdog is on.
- `human-step`: a step only the user can do; exact steps and how success looks.
- `scope: public` only if the text could stand in a public repository. Never include tokens, server names, private
  paths, email addresses or other people's data: say where they are kept instead.

## Facts, notices, shared servers
- `atlas find <words>`, then `atlas show <id>`. Nothing there but it matters: measure it and send it as a `fact`.
- Something that changes another project's plans: `atlas notice post --to <project|all> --text "..."`; add
  `--scope public` only if the text could stand in a public repository, otherwise it reaches only projects that accept private text.
- Before a job on a shared server: `atlas board list`, then
  `atlas board claim <server> --project {{ID}} --gpus 0,1 --hours 8 --purpose "..."`; release it when the job ends. A
  refused claim is a question for the user, not a reason for `--force`.
