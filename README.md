# Atlas

**The one harness you need for all your Claude Code projects.**

Claude Code works well in one repository. With several, you become the glue: every project has its own half-finished
CLAUDE.md, a lesson learned in one is unknown in the next, a background session has been waiting for your answer and you did
not notice, and the usage limit arrives before the end of the week.

Atlas is a hub that takes over this part. It sets each project up the same way, carries what you learned from one to the
next, shows and controls the sessions of all of them, and tells you whether your weekly usage will last.

![You talk to the Atlas hub. The hub keeps the knowledge base and your data, puts messages and new sessions into the projects, and gets results and lessons back. Every project keeps its own rules.](docs/images/overview.svg)

Arrows to and from one project hold for all of them. You can still work in every project directly, as before.

[Quick start](#quick-start) · [How it works](#how-it-works) · [Modules](#modules) · [Daily use](#daily-use) ·
[Safety](#safety) · [Platforms](#platforms) · [More documentation](#more-documentation)

## What you get

- **A working harness for each project**: standing orders, permissions, a handover between sessions, and a scan for private
  strings that you can install as a pre-push hook. Larger projects also get reviewer, worker and supervisor agents. A second template adds what research code needs: experiment protocol,
  experts, literature, run queues.
- **One place for knowledge**: facts about your machines, lessons and practices, searchable from every project. Atlas ships with a
  first set in `kb/`.
- **All sessions in view**: list, start, hand over and clear, stop, from the hub.
- **Usage pacing**: what each project costs, and whether the week lasts. When it would not, `atlas spawn` refuses to start
  more sessions unless you say so.
- **A setup that detects first**: your system, tools, plan, projects, remotes, test commands and whether a repository is public. It
  asks only for the rest.
- **Eight optional modules**, all off at first: [what they do](#modules).

Everything you keep is Markdown, JSON or CSV on your machine. There is no service and no telemetry, and if you delete Atlas, your projects go
on working.

## Quick start

You need git, Python 3.9 or newer and [Claude Code](https://code.claude.com/docs), logged in. Nothing else is installed.
With `gh` logged in, Atlas can also tell whether a GitHub repository is public; without it, and on other hosts, a project counts as
public unless you add `--accepts private`.

**1. Set up the hub.** Best next to your projects:

```bash
git clone https://github.com/alex-jke/atlas.git atlas
cd atlas
bin/atlas setup                              # asks in the terminal
```

Or start `claude` in the folder and say "set up Atlas". `bin/atlas setup --yes` accepts what was detected and asks nothing.
To write `atlas` instead of `bin/atlas`, as the rest of this page does: `ln -s "$PWD/bin/atlas" ~/.local/bin/atlas` (a folder on your PATH).

**2. Connect a project.** The preview names every file first. Existing files are never overwritten; an existing CLAUDE.md
or `.claude/settings.local.json` is added to:

```bash
bin/atlas projects                           # the repositories in your projects folder
bin/atlas onboard ../my-project              # shows what it would add, writes nothing
bin/atlas onboard ../my-project --apply      # adds it
```

For research code add `--template research`.

**3. Start a new Claude session in the project** and accept its trust prompt. Done. To scan for private strings before each push, run
`.claude/tools/pre_push_scan.sh --install` there once.

A project that already has a CLAUDE.md or settings keeps them and gets less: a short Atlas block, hooks, agents and tools, but not
the working rules and permissions. Compare with `templates/base/` and copy what you want; `atlas drift` lists which practices are
missing. More options (tiers, missions, test commands): [docs/USAGE.md](docs/USAGE.md).

## How it works

### What one project learns, the others get

A project never writes into another project. It leaves a message in its own outbox. When you say "curate", the hub collects the
messages, keeps what is worth keeping, and passes on what others can use.

```mermaid
flowchart LR
    A["<b>Project A</b><br/>ends a task,<br/>writes to its outbox"]
    C["<b>Hub</b><br/>collects and<br/>curates"]
    K[("<b>Knowledge base</b><br/>facts, lessons,<br/>practices")]
    D["<b>Your desk</b><br/>steps only<br/>you can do"]
    S["<b>atlas send</b><br/>checks format,<br/>scope, secrets"]
    B["<b>Project B</b><br/>sees it at the next<br/>session start"]

    A -->|"lesson, fact,<br/>question"| C
    C -->|"keep"| K
    C -->|"needs you"| D
    C -->|"proposal,<br/>answer"| S
    S -->|"inbox"| B
    B -->|"applied, declined<br/>or later"| C
    K -.->|"atlas find"| B

    classDef hub fill:#e3e9fa,stroke:#2348c4,color:#16202c
    classDef data fill:#daf0ec,stroke:#0c6a62,color:#16202c
    classDef you fill:#fbebd5,stroke:#9a4a08,color:#16202c
    classDef project fill:#ffffff,stroke:#566273,color:#16202c
    class C,S hub
    class K data
    class D you
    class A,B project
```

A message is information, never an approval: project B decides under its own rules what to do with it. A project whose repository is
public, or not known to be private, receives only messages marked `public`.

### Sessions stay small and hand over

Every call reads the whole context again, so long sessions are the largest cost. Atlas makes it easy to stop in time: the state goes
into a short handover file, and the next session starts from it.

```mermaid
flowchart LR
    N["<b>New session</b><br/>reads the handover<br/>and open messages"]
    W["<b>Work</b>"]
    Q{"Context above<br/>110k tokens?"}
    H["<b>Handover</b><br/>state, open items,<br/>next step"]
    X["<b>Clear</b><br/>you: /clear<br/>hub: atlas clear"]

    N --> W
    W -->|"each prompt"| Q
    Q -->|"no"| W
    Q -->|"yes: a hint"| H
    H --> X
    X -->|"fresh context"| N

    classDef hub fill:#e3e9fa,stroke:#2348c4,color:#16202c
    classDef data fill:#daf0ec,stroke:#0c6a62,color:#16202c
    classDef project fill:#ffffff,stroke:#566273,color:#16202c
    class N,W project
    class Q,X hub
    class H data
```

The threshold is a setting (`context_nudge_k`). `atlas clear` works on idle background sessions of projects that allow it: it stops the
session, has it write the handover if that is older than its last work, checks the file, and starts a fresh session. Only you can
clear an interactive one.

### The week should last

The status line shows and logs your plan usage. Atlas compares the share you used with the share of the week that has passed.

```mermaid
flowchart LR
    L["<b>Status line</b><br/>logs plan usage"]
    P["<b>atlas budget</b><br/>used % against<br/>elapsed %"]
    G["<b>On pace</b><br/>atlas spawn<br/>may start sessions"]
    R["<b>Over pace</b><br/>atlas spawn<br/>refuses"]
    U["<b>Unknown</b><br/>says so,<br/>does not block"]

    L --> P
    P --> G
    P --> R
    P --> U

    classDef hub fill:#e3e9fa,stroke:#2348c4,color:#16202c
    classDef good fill:#daf0ec,stroke:#0c6a62,color:#16202c
    classDef stop fill:#fbebd5,stroke:#9a4a08,color:#16202c
    classDef project fill:#ffffff,stroke:#566273,color:#16202c
    class L project
    class P hub
    class G good
    class R stop
    class U project
```

A few points of lead are fine. It also refuses when the week is nearly used up, the 5-hour window is nearly full, or the pace of the
last 24 hours would empty the week. This is `budget.mode=auto`, which the setup proposes on plans with limits. Other modes: a weekly amount in USD at API list prices (`usd`), no sessions while the limits
are unknown (`plan`), or no pacing (`none`). A session you start yourself with `/to` is your decision: the budget does not refuse it.

## Modules

The core works without any of them. Each one is off until you turn it on.

![Where the modules plug in: watchdog and away between the projects and you, remote_control and overview between you and the hub, board between your projects, weekly_review, second_model and updates at the hub.](docs/images/modules.svg)

Turn one on with `atlas setup --set modules.NAME=yes`, off with `=no`. Some need one more step:

| module | what it does | what it needs | then |
|---|---|---|---|
| `watchdog` | Every 15 minutes: tells you when a background session has waited for you for 10 minutes, or a project asks a question. If you allow it, also clears large idle sessions | a scheduler; a [notification method](#notifications-and-recurring-jobs), otherwise you see it only in the hub | `atlas schedule activate watchdog` |
| `away` | While you are away, permission prompts and questions are refused, so sessions go on with other work instead of waiting. It never approves anything, and ends by itself | two hooks in your own Claude settings | `atlas away install --apply`, then `atlas away on 3` for three hours |
| `remote_control` | Keeps a Claude Remote Control entry point into the hub running, so you can reach it from your phone | a scheduler; a Claude Code login that offers Remote Control | `atlas schedule activate remote-control` |
| `overview` | A local page, served while the command runs, with budget, sessions, board, mail, desk and tickets. Costs no tokens | nothing | `atlas overview`, open the address it prints |
| `board` | Projects claim a shared server or its GPUs before they start a job; a clash is refused. It keeps your own projects apart, it does not lock the machine | nothing; server names if you want only those accepted | `atlas board claim box --project ID --gpus 0,1 --hours 8` |
| `weekly_review` | Once a week: reads the transcripts and names at most five bottlenecks of your setup, each checked against the evidence, with a proposed fix | a scheduler; usage for one hub session | `atlas schedule activate weekly-review` |
| `second_model` | Gives bulk reading, drafts and reviews to another model. It gets only text, runs in an empty folder, and gets nothing that looks like a secret. By default files of your connected private projects are refused | `agy` (Gemini), Ollama with a model name, or any command of yours | `atlas ask answer.md prompt.md source.py` |
| `updates` | A queue for reports by email or web page. Each needs a note on who checked it, and goes out when you approve it | a command of yours that delivers one file: `updates.command` | `atlas updates queue report.pdf --title "Week 3" --checked "Sam, against the logs"` |

Details, settings and limits of each: [docs/MODULES.md](docs/MODULES.md).

### Notifications and recurring jobs

Two settings that modules build on. `notify.method` is `desktop`, `ntfy` (phone), `command` (your own) or `none`; try it with
`atlas notify "Atlas" "test"`. `scheduler` is `launchd`, `systemd`, `cron` or `none`; the setup detects it. `atlas schedule show JOB` prints
what would be installed, `atlas schedule remove JOB` takes it out. No job starts until you activate it.

## Daily use

| you want to | do |
|---|---|
| see everything at a glance | `atlas status`, `atlas sessions`, `atlas budget` |
| give a project a task from the hub | `/to my-project fix the flaky test`, once its registry entry [allows sessions](docs/USAGE.md#let-the-hub-start-sessions) |
| know what is new across projects | say "curate" in the hub |
| find a fact or lesson | `atlas find words` |
| see what your usage goes to | `atlas usage --days 7` |
| change settings, turn a module on | `atlas setup` again, or `atlas setup --set modules.watchdog=yes` |

The full list of abilities with their status: [docs/ABILITIES.md](docs/ABILITIES.md).

## Safety

- **Your data stays local.** Configuration, registry, own notes and mail are in `local/`, which git ignores.
- **Projects keep their rules.** Atlas writes into a project at onboarding, after a preview, and later only into its inbox, until you disconnect it.
- **Private stays private.** Public repositories, and those not known to be private, get only messages and notices marked `public`. With
  the module `board` they also see the server, GPUs and project name of each claim.
- **Nothing outward without you.** The shipped permissions ask before a push and deny `git push --force` and `-f`; scheduled jobs and modules start
  only when you turn them on. A project with its own `.claude/settings.json` keeps that file, so copy over the rules you want.
- **No credentials.** Atlas never asks for or stores passwords or tokens.

**Limits.** Permission rules and hooks reduce mistakes; they are not a security boundary: `grep -r` from the folder above, or a script,
can still read a closed project. For one, turn on Claude Code's sandbox: **it is off unless you onboard with `--sandbox`**. Pattern scans
miss what they have no pattern for: add your own terms.

Exactly what is written, read and sent, and the exceptions: [docs/SAFETY.md](docs/SAFETY.md).

## Platforms

| | macOS | Linux |
|---|---|---|
| command line tool, hooks, onboarding | tested | written for it, **not tested** |
| recurring jobs | launchd | systemd user timers or cron, **not tested** |
| desktop notifications | built in | `notify-send`, **not tested** |

Windows is not supported; WSL may work like Linux. On plans without usage limits in the status line, set a weekly amount
(`budget.mode=usd`) or turn pacing off (`none`).

## One question

About a week after the setup, Atlas has Claude ask you once, in an interactive hub session: "Do you like Atlas?" If you say yes, it
asks separately whether to star the repository with your GitHub account, and does so only after a second yes and Claude Code's
own permission prompt. It never asks again. To turn the question off: `bin/atlas setup --set feedback.ask=no`.

## More documentation

| | |
|---|---|
| [docs/USAGE.md](docs/USAGE.md) | onboarding options, letting the hub start sessions, tickets, notices, pages, update and remove |
| [docs/MODULES.md](docs/MODULES.md) | every module: how it works, settings, limits; your own commands |
| [docs/SAFETY.md](docs/SAFETY.md) | the safety model in full |
| [docs/ABILITIES.md](docs/ABILITIES.md) | every ability and its status, and what is not included |
| [docs/DESIGN.md](docs/DESIGN.md) | why it is built this way |
| [docs/FORMAT.md](docs/FORMAT.md) | the file formats |

**Update**: `git pull`, then `bin/atlas check`. **Remove a project**: `atlas disconnect ID` shows what goes, `--apply` does it. Files you changed,
such as your notes, stay. [Removing Atlas](docs/USAGE.md#update-move-remove) takes a few more steps.

## Development

`python3 -m unittest discover -s tests` runs the tests; they use temporary folders and no network. Contributions must be free of
personal data: `bin/atlas scan --history` before each push.

MIT license, see [LICENSE](LICENSE).
