# Atlas

**The one harness you need for all your Claude Code projects.**

Atlas is a hub for people who run Claude Code in more than one repository. It sets each project up the same way, remembers what
you learned in one project for the next, shows and controls the sessions of all of them, and makes your weekly usage last.

- **Sets itself up.** It detects your system, tools, plan, projects, remotes, test commands and whether a repository is public, and
  asks only for the rest.
- **A working harness for each project**: standing orders, permissions, handover between sessions, reviewer and supervisor agents, a scan
  for private strings before each push. A second template adds what research code needs: experiment protocol, experts, literature,
  run queues. A project that already has a CLAUDE.md or settings keeps them and gets less: a short Atlas block, hooks, agents and
  tools, but not the working rules and permissions. Compare with `templates/base/` and copy what you want; `atlas drift` lists the
  difference.
- **One place for knowledge**: facts about your machines, lessons and practices, searchable from every project.
- **All sessions in view**: list, start, hand over and clear, stop.
- **Usage pacing**: what each project costs, and whether the week lasts.
- **Optional modules**, all off at first: a second model, a board for shared servers, a watchdog with notifications, Remote Control, a
  weekly review, outgoing updates, an overview page, an away mode.

The full list with the status of each ability: [docs/ABILITIES.md](docs/ABILITIES.md).

## Quick start

You need git, Python 3.9 or newer and [Claude Code](https://code.claude.com/docs), logged in. Nothing else is installed.

```bash
git clone https://github.com/alex-jke/atlas.git atlas     # best next to your projects
cd atlas
bin/atlas setup                              # asks in the terminal
```

Or start `claude` in the folder and say "set up Atlas": the skill `setup` asks the same questions. `bin/atlas setup --yes` accepts what was
detected and asks nothing.

Then connect a project:

```bash
bin/atlas projects                           # the repositories in your projects folder
bin/atlas onboard ../my-project              # shows what it would add, writes nothing
bin/atlas onboard ../my-project --apply      # adds it; existing files are never overwritten
```

Give what the detection cannot know in the same command: `--mission "one sentence"`, `--test "command"`. Gaps that are left are
listed at the end; fill them in the project. Then start a new Claude session there and accept its trust prompt (the hub cannot start
sessions in a folder you have not trusted), and you are done. For research code add
`--template research`. `--tier S|M|L` chooses how much harness; by default it follows the size of the repository.

On macOS, a folder outside `~/Documents`, `~/Desktop` and `~/Downloads` saves you trouble with scheduled jobs. To call `atlas` from
everywhere: `ln -s "$PWD/bin/atlas" ~/.local/bin/atlas`.

## Daily use

| you want to | do |
|---|---|
| see everything at a glance | `atlas status`, `atlas sessions`, `atlas budget` |
| give a project a task from the hub | `/to my-project fix the flaky test`, once its registry entry allows sessions |
| know what is new across projects | say "curate" in the hub |
| find a fact or lesson | `atlas find words` |
| see what your usage goes to | `atlas usage --days 7` |
| change settings, turn a module on | `atlas setup` again, or `atlas setup --set modules.watchdog=yes` |
| start or stop a recurring job | `atlas schedule show JOB`, `atlas schedule activate JOB`, `atlas schedule remove JOB`; jobs: `watchdog`, `weekly-review`, `remote-control`, once the module is on |

To let the hub start sessions in a project, onboard it with `--dispatch allowed`, or set `dispatch: allowed` and
`dispatch_tasks: [session]` in `local/projects/<id>.md`. Handing over and restarting idle sessions (`atlas clear`, and the watchdog's
`auto_clear`) needs `clear` in that list too: `dispatch_tasks: [session, clear]`. No command sets that; it is your edit.

## Modules in use

Turn one on with `atlas setup --set modules.NAME=yes`.

| module | first steps |
|---|---|
| `away` | `atlas away install` shows the two hooks it needs in your own Claude settings (every Claude config folder), `--apply` adds them and keeps a dated backup. Then `atlas away on 3` before you leave for three hours, `atlas away off` when you are back: it lists what was refused |
| `board` | `atlas board claim box --project ID --gpus 0,1 --hours 8 --purpose "..."`, `atlas board list`, `atlas board release box --project ID`; a clash is refused |
| `updates` | set `updates.command`, then `atlas updates queue report.pdf --title "Week 3" --checked "Sam, against the logs"`; it refuses without `--checked`. `atlas updates list`, `approve ID`, `hold ID` |
| `second_model` | write the instructions into a file: `atlas ask answer.md prompt.md source.py`. All arguments are files |
| `weekly_review` | `atlas schedule activate weekly-review`. With the default `second_model.data_rule=public-only` it gets no draft from the second model, because its input quotes your prompts |
| `overview` | `atlas overview`, then open the address it prints |
| `watchdog`, `remote_control` | `atlas schedule activate JOB` |

Always there: `atlas ticket new "TITLE"` and `atlas ticket set T0001 --status done --note "evidence"`; `atlas notice post --to all --text "..."`
tells the sessions of other projects (private unless you add `--scope public`: then it also reaches projects that accept only public
text; from the hub, name the sender with `--from ID`); `atlas page out.html "Title" a:First:first.md` makes one HTML page from Markdown.

Your own commands (`notify.command`, `updates.command`, `second_model.command`) are typed as in a terminal, quotes included:
`atlas setup --set 'notify.command=my-notifier --title {title} {message}'`. They run without a shell, so `>`, `|` and `$NAME` do not
work; for those use a script, or a JSON list: `["sh", "-c", "echo \"$1\" >> ~/notes.log", "sh", "{message}"]`. A placeholder
must be a word of its own (`--title {title}`, not `--title={title}`) and stand after the script or program text, otherwise the
text could run as code. Atlas refuses that for the shells and languages it knows; it cannot know every program, so do not give a
placeholder to one that runs its argument.

## Safety model

- **Your data stays local.** Configuration, registry, own notes and mail are in `local/`, which git ignores. Atlas has no telemetry. It
  contacts the network only for what you turn on (ntfy, your own commands, the second model), for `git fetch` at session start, and to
  ask GitHub through your `gh` whether a project is public (`--offline` skips that).
- **Projects keep their rules.** Atlas writes into a project at onboarding, after a preview, and later only into its inbox. By default git
  does not see the added files. Exception: a project that already tracks `.claude/`; there new files show up as untracked and an
  existing CLAUDE.md as changed.
- **Private stays private.** A project whose repository is public, or not known to be private, receives only messages marked
  `public`. `atlas find`, `show` and `usage` called in it leave out private entries and the other projects, and so they do in a repository Atlas does not know (also in
  a home folder that is a git repository: call them from the hub). Messages, notices and jobs for the second model with something like a token in them are refused.
- **Sessions stay in their lane.** Setup and onboarding write deny rules: hub sessions may not edit the files of your projects
  (`.claude/settings.local.json` of Atlas), and a project's sessions may not read other connected private projects. A project
  learns about ones connected later when you run `atlas onboard PATH --apply` for it again; the preview tells you.
- **Nothing outward without you.** The shipped permissions ask before a push and deny a forced one (if a project
  already has a `.claude/settings.json`, yours stays, and you copy over what you want from `templates/base/`); the agents are told to ask
  before anything others can see. Scheduled jobs and modules start only when you turn them on.
- **No credentials.** Atlas never asks for or stores passwords or tokens. Log in to `gh` or the second model yourself.
- **Limits.** Permission rules and hooks reduce mistakes; they are not a security boundary: `grep -r` from the folder above, or a
  script, can still read a closed project. For one, turn on Claude Code's sandbox: **it is off unless you onboard with `--sandbox`**.
  Rules also cannot match a folder with a backslash in its name; onboarding says so. Pattern scans miss what they have no pattern for: add your own terms.

## One question

About a week after the setup, Atlas has Claude ask you once, in an interactive hub session: "Do you like Atlas?" If you say yes, it
asks separately whether to star the repository with your GitHub account, and does so only after a second yes and Claude Code's
own permission prompt. It never asks again. To turn the question off: `bin/atlas setup --set feedback.ask=no`.

## Platforms

| | macOS | Linux |
|---|---|---|
| command line tool, hooks, onboarding | tested | written for it, **not tested** |
| recurring jobs | launchd | systemd user timers or cron, **not tested** |
| desktop notifications | built in | `notify-send`, **not tested** |

Windows is not supported; WSL may work like Linux. On plans without usage limits in the status line, set a weekly amount
(`budget.mode=usd`) or turn pacing off (`none`).

## Update, remove

Update: `git pull`, then `bin/atlas check`. If you move the folder, run `atlas onboard PATH --apply` again for each project, and
`atlas away install --apply` if you use away mode; until then the hooks do nothing.

Remove a project: `atlas disconnect ID` shows what goes, `--apply` does it. Files you changed, such as your notes, stay. Remove Atlas:
disconnect the projects, `atlas away uninstall --apply` if you used away mode, `atlas schedule remove JOB` for active jobs, then delete the folder and `~/.cache/atlas`.

## Development

`python3 -m unittest discover -s tests` runs the tests; they use temporary folders and no network. Design: [docs/DESIGN.md](docs/DESIGN.md), file
formats: [docs/FORMAT.md](docs/FORMAT.md). Contributions must be free of personal data: `bin/atlas scan --history` before each push.

MIT license, see [LICENSE](LICENSE).
