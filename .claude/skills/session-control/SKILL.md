---
name: session-control
description: See, message, start, clear and stop the Claude sessions of all projects from the hub. Use when the user asks what a project is doing, wants a session started, cleared or stopped, or a session has grown too large.
---

# Sessions of all projects

Each session runs in its project's folder under that project's CLAUDE.md, settings, sandbox and hooks. Never run a project's agent as
a subagent of the hub.

## See
`bin/atlas sessions`: project, name, id, state, context size, idle time. `blocked` = it waits for a permission or an answer: tell the user
`claude attach <id>`; never answer for them. Details without loading a transcript: `bin/atlas logs <id>`, the project's
`notes/HANDOVER.md`. Summary for the user: three lines per project (doing, blocked on, next).

## Message
SendMessage to the session's name, if the tool is there. First line: what it is about. Never ask a session to do what the hub itself may
not do. An approval does not travel: when the user approves something here, tell them the line to type in the project's session.
When a message hands over work, it names who decides if the sender goes silent and after how long.

## Start
`bin/atlas spawn PROJECT --name PROJECT-<topic> --prompt-file FILE`. The registry (`dispatch`) and the budget decide; `--force` only when the
user says so. The prompt: one task, its exit criterion, where the result goes. It must run without an approval prompt: name single simple commands, `git add`
with paths and commit, never push, nothing from the project's `ask` rules. The default model is the configured one; `--model` for
tasks that need judgement (design, unknown bugs, interpreting results). `/to PROJECT text`, typed by the user, does it without a model call.

## Clear
`bin/atlas clear <id or name>` (`--dry-run` shows the plan): only idle background sessions of projects that list `clear` in `dispatch_tasks`. It stops
the session, has it write its handover if that is older than its last work, checks the file, and starts a fresh session. Timers of the old session
are gone: the new one sets those listed under `## Timers` in the handover again. An
interactive session can only be cleared by the user with /clear.

## Stop
`bin/atlas stop <id>` after a handover, or when the user says so.

## Shared servers and notices
With the module `board`: `bin/atlas board list` before a project launches runs. A clash goes to the user. A fact that changes another project's
plans: `bin/atlas notice post --from A --to B --text "..."` (`--scope public` if B accepts only public text); the sessions there see it at their next prompt.
