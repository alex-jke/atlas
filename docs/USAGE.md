# Using Atlas

The short version is in the [README](../README.md). `atlas COMMAND --help` explains a command.

## The setup

`bin/atlas setup` asks in the terminal; `--yes` accepts what was detected; `--set KEY=VALUE` changes single settings. In a Claude session in the
Atlas folder, the skill `setup` asks the same questions. Run it again at any time; `atlas config` shows the result.

To call `atlas` from everywhere: `ln -s "$PWD/bin/atlas" ~/.local/bin/atlas`. On macOS, choose a folder outside `~/Documents`, `~/Desktop` and
`~/Downloads`: in those, scheduled jobs need a small launcher that Atlas compiles with `cc`, and perhaps Full Disk Access for it.

## Onboarding options

`atlas onboard PATH` is a preview until you add `--apply`.

| option | meaning |
|---|---|
| `--mission "one sentence"` | what the project is for |
| `--test "command"`, `--lint "command"` | if the detected one is missing or wrong |
| `--template research` | adds experts, experiment protocol, literature, forks, servers, run queues |
| `--tier S\|M\|L` | how much harness; by default S up to 40 commits, L above 500 commits or with more than 2 contributors, else M. Reviewer and worker agents come with M, supervisor and verifier with L ([DESIGN.md](DESIGN.md)); the research template has a supervisor at every tier |
| `--accepts public\|private` | which messages may reach it; detected from the repository's visibility |
| `--dispatch never\|ask\|allowed` | `allowed` lets the hub start sessions there. With `ask` (the default) it may only propose the command, with `never` not even that; `atlas spawn` and `/to` refuse both |
| `--sandbox` | also turns on Claude Code's Bash sandbox: Bash writes only to the project and caches and reaches only listed domains. On Linux it needs `bubblewrap` and `socat` |
| `--tracked` | the harness files are meant to be committed |

Gaps that are left are listed at the end; fill them in the project. Then start a new Claude session there and accept its trust prompt: the
hub cannot start sessions in a folder you have not trusted.

The scan for private strings runs before each push only after you install it, once per project:
`.claude/tools/pre_push_scan.sh --install`.

## Let the hub start sessions

At the first onboarding, add `--dispatch allowed`. For a project that is already connected, set `dispatch: allowed` and `dispatch_tasks: [session]` in
`local/projects/<id>.md`. Handing over and restarting idle sessions (`atlas clear`, and the watchdog's `auto_clear`) needs `clear` in
that list too: `dispatch_tasks: [session, clear]`. No command sets that; it is your edit.

Then `/to my-project TEXT`, typed in the hub, starts a session there without a model call. `atlas spawn` does the same for the hub's agent
and refuses when the week would not last. `/to` counts as your decision: the budget does not stop it, and it uses `claude.hard_model` (opus),
while `spawn` uses the cheaper `claude.spawn_model` (sonnet).

## Always there

- **Tickets**: `atlas ticket new "TITLE"`, `atlas ticket list`, `atlas ticket set T0001 --status done --note "evidence"`.
- **Notices**: `atlas notice post --to all --text "..."` tells the sessions of other projects at their next prompt. Private unless you add
  `--scope public`: then it also reaches projects that accept only public text. From the hub, name the sender with `--from ID`.
- **Pages**: `atlas page out.html "Title" a:First:first.md` makes one HTML page from Markdown (needs pandoc).
- **Drift**: `atlas drift` shows which project follows which practice, and stale copies of facts.

## Update, move, remove

Update: `git pull`, then `bin/atlas check`. If you move the folder, run `atlas onboard PATH --apply` again for each project, and
`atlas away install --apply` if you use away mode; until then the hooks do nothing. Also run `atlas schedule activate JOB`
again for each active job, and renew the `atlas` link.

Remove a project: `atlas disconnect ID` shows what goes, `--apply` does it. Files you changed, such as your notes, stay. Remove Atlas:
disconnect the projects, `atlas away uninstall --apply` if you used away mode, `atlas schedule remove JOB` for active jobs, then delete the
folder, `~/.cache/atlas`, the `atlas` link and, if they exist, `~/.local/share/atlas` and `~/Library/Logs/atlas-*.log`.
