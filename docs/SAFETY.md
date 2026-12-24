# Safety model

- **Your data stays local.** Configuration, registry, own notes and mail are in `local/`, which git ignores. Atlas has no telemetry. It
  contacts the network only for what you turn on (ntfy, your own commands, the second model), at session start in projects of tier M and L for `git fetch` and, through
  your `gh`, the state of the project's CI, and at onboarding to ask GitHub through `gh` whether a project is public (`--offline` skips
  that).
- **Projects keep their rules.** Atlas writes into a project at onboarding, after a preview, and later only into its inbox. `atlas disconnect` takes it out
  again, and removes the rules about that project from the settings of others. By default git
  does not see the added files. Exception: a project that already tracks `.claude/`; there new files show up as untracked and an
  existing CLAUDE.md as changed.
- **Private stays private.** A project whose repository is public, or not known to be private, receives only messages marked
  `public`. `atlas find`, `show` and `usage` called in it leave out private entries and the other projects, and so they do in a repository Atlas
  does not know (also in a home folder that is a git repository: call them from the hub). Messages, notices and jobs for the second model
  with something like a token in them are refused. With the module `board` on, every connected project sees the server, GPUs, end and project name
  of each claim; those that accept only public text do not see its purpose.
- **Sessions stay in their lane.** Setup and onboarding write deny rules: hub sessions may not edit the files of your projects
  (`.claude/settings.local.json` of Atlas), and a project's sessions may not read other connected private projects. A project
  learns about ones connected later when you run `atlas onboard PATH --apply` for it again; the preview tells you.
- **Nothing outward without you.** The shipped permissions ask before a push and deny `git push --force` and `git push -f`; other spellings of a forced push
  only ask (if a project
  already has a `.claude/settings.json`, yours stays, and you copy over what you want from `templates/base/`); the agents are told to ask
  before anything others can see. Scheduled jobs and modules start only when you turn them on.
- **No credentials.** Atlas never asks for or stores passwords or tokens. Log in to `gh` or the second model yourself.
- **Limits.** Permission rules and hooks reduce mistakes; they are not a security boundary: `grep -r` from the folder above, or a
  script, can still read a closed project. For one, turn on Claude Code's sandbox: **it is off unless you onboard with `--sandbox`**.
  Rules also cannot match a folder with a backslash in its name; onboarding says so. Pattern scans miss what they have no pattern for: add
  your own terms.
