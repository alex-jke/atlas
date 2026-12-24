# Modules

`atlas` below means `bin/atlas` in the Atlas folder, unless you [linked it](USAGE.md#the-setup).

All eight are off at first. `atlas setup` asks about each; `atlas setup --set modules.NAME=yes` turns one on, `=no` off. `atlas config` lists
the ones that are on. Settings are changed the same way: `atlas setup --set watchdog.wait_min=20`.

Three modules are recurring jobs. After turning one on, start it: `atlas schedule show JOB` prints what would be installed,
`atlas schedule activate JOB` installs it, `atlas schedule remove JOB` takes it out. Remove a job before you turn its module off.

## `watchdog`

Runs every 15 minutes (job `watchdog`). It tells you, by a notification and by a notice in the hub, when

- a background session has waited for your input for `watchdog.wait_min` minutes (10), once per wait;
- a project puts a message of type `question` into its outbox.

With `watchdog.auto_clear=yes` (off by default) it also hands over and restarts at most one session per run: idle for 60 minutes, with a
context of 150 thousand tokens or more, in a project whose registry entry lists `clear` in `dispatch_tasks`. Interactive sessions are never
touched. It also sends the updates that are due if you turned `updates.auto_send` on.

`atlas watchdog --dry-run` prints what it would do. Its log: `local/state/watchdog.log`.

## `away`

While it is on, every permission prompt and question in your Claude sessions is refused with a note to skip that step, write it down for
you and go on with other work. It never approves anything, and it also refuses prompts you could have answered from a phone.

1. `atlas away install` shows the two hooks it needs in your own Claude settings (every Claude config folder); `--apply` adds them and
   keeps a dated backup.
2. `atlas away on 3` before you leave for three hours (4 without a number, at most 120). It ends by itself.
3. `atlas away off` when you are back; it lists what was refused, by time, folder and tool.

The hooks act in every Claude session under those config folders, also in projects not connected to Atlas. Turning the module off does not
end an absence that has begun; `atlas away off` does. `atlas away uninstall --apply` removes the hooks.

## `remote_control`

Keeps `claude remote-control` running in the Atlas folder (job `remote-control`), so you can reach the hub from your phone under the name
`atlas-hub`. It needs a Claude Code version and login that offer Remote Control; Atlas does not check that. With cron it is started at boot
only and not restarted when it ends.

## `overview`

`atlas overview` serves a page on `127.0.0.1:8765` (`--port` for another): budget, sessions with their last tool calls, board, mail, desk and
tickets. It is built anew on every load and costs no tokens. `--out FILE` writes it to a file instead. It can show files of your registered
projects, but not secret-looking ones, and answers only requests to this machine's own address.
It runs until Ctrl-C; other users and programs on the machine can open it meanwhile.

## `board`

A list of who uses which server until when, for projects that share machines.

```bash
atlas board claim box --project ID --gpus 0,1 --hours 8 --purpose "..."
atlas board list
atlas board release box --project ID
```

Without `--gpus` a claim covers all of them, without `--hours` 12 hours; it ends by itself. A clash with another project is refused. The
other projects see claims and releases at their next prompt, and the status line shows the active ones. With `board.servers=box1,box2` only
those names are accepted. A project has one claim per server: a new one replaces
the old, so name all GPUs you use. Projects that accept only public text see a claim without its purpose. It is not a lock: Atlas never contacts the server, and other people do not see the board.

## `weekly_review`

Once a week (job `weekly-review`; `weekly_review.weekday`, `hour` and `minute`, by default Sunday 15:07):

1. A script extracts signals from the week's transcripts: your prompts, tool errors, repeated commands, usage. This costs no tokens.
2. With the module `second_model` on, that model may write a draft. With the default `second_model.data_rule=public-only` it does not,
   because the signals quote your prompts.
3. A hub session checks the evidence and writes at most five bottlenecks with proposed fixes to `local/reports/weekly/`. This one uses
   your plan; it is not started when the budget says no, or with `weekly_review.start_session=no`.

`weekly_review.exclude_projects=a,b` leaves projects out. The hub tells you when a review is overdue.

## `second_model`

`atlas ask answer.md prompt.md source.py` sends the instructions in `prompt.md` and the files after it to another model and writes its answer to
`answer.md`. All arguments are files. The job costs no Claude tokens. Check the answer like the report of a stranger.

| `second_model.preset` | needs |
|---|---|
| `agy` | the `agy` command, logged in; runs Gemini |
| `ollama` | Ollama, and a model name in `second_model.model` |
| `custom` | `second_model.command`; the prompt goes to its standard input, or stands where you write `{prompt}` |

The model gets text only and runs in an empty folder. Files that look secret, and any text with something like a token in it, are
refused. `second_model.data_rule=public-only` (the default) also refuses attached files from `local/` and from projects that accept private
messages; `all-but-secrets` allows them. The rule looks at the attached files, not at what you write in the prompt, and knows
only connected projects: a file from any other folder is sent. The model is told to use no tools; whether a command of yours could, is up to
that command. With `agy`, or wherever `{prompt}` is an argument, a job can have 120 kB; every job has 30 minutes. What you send
goes to whoever runs the model.

## `updates`

Reports that leave your machine, with a stop before they do. Atlas has no mail access of its own: `updates.command` is your way to deliver one file.

```bash
atlas setup --set 'updates.command=my-mail-script {file} {title}'
atlas updates queue report.pdf --title "Week 3" --checked "Sam, against the logs"
atlas updates list
atlas updates approve ID        # or: hold ID
```

`queue` refuses without `--checked`, and refuses files that look like they hold a secret (it cannot look inside compressed ones, such as most PDFs). A newer update with the same title replaces a waiting one. If
the command fails, the update is held. If it takes longer than two minutes, the update stays at `sending`, because it may have gone out: check,
and queue it again if it did not.

By default nothing goes out without your approval. With `updates.auto_send=yes`, an update that nobody held is sent after
`updates.review_hours` (12). The watchdog does that, so it needs the module `watchdog` and its job.

## Notifications

`notify.method`: `none`, `desktop`, `ntfy` or `command`. Try it with `atlas notify "Atlas" "test"`.

For `ntfy`, put the topic into the environment variable `ATLAS_NTFY_TOPIC` or, for scheduled jobs, into the file `local/ntfy-topic`.
Anyone who knows the topic can read it, so choose one that nobody guesses: notifications name
projects, sessions, questions and file paths. `notify.ntfy_server` sets a server of your own.

## Your own commands

`notify.command`, `updates.command` and `second_model.command` are typed as in a terminal, quotes included:
`atlas setup --set 'notify.command=my-notifier --title {title} {message}'`. They run without a shell, so `>`, `|` and `$NAME` do not
work; for those use a script, or a JSON list: `["sh", "-c", "echo \"$1\" >> ~/notes.log", "sh", "{message}"]`.

A placeholder must be a word of its own (`--title {title}`, not `--title={title}`) and stand after the script or program text, otherwise the
text could run as code. Atlas refuses that for the shells and languages it knows; it cannot know every program, so do not give a
placeholder to one that runs its argument.
