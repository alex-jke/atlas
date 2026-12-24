# {{NAME}}: standing orders

## Mission
{{MISSION}}

## Facts
- Languages: {{LANGUAGES}} · default branch: `{{DEFAULT_BRANCH}}` · CI: {{CI}} · repository: {{VISIBILITY}}
- Tests: `{{TEST_COMMAND}}` · lint: `{{LINT_COMMAND}}`
- Plan `notes/PLAN.md` · state, decisions, log `notes/NOTES.md` · handover `notes/HANDOVER.md`

## Working mode
- **Without asking**: work whose mistakes the existing checks would catch: refactoring covered by tests, tests, docs, tooling.
- **Ask first**: design choices with real trade-offs, changes to behaviour users rely on, new dependencies, anything under
  hard rule 2.

## Hard rules
1. **Evidence before claims.** "Works", "fixed", "identical" need command output. Say what you did not verify.
2. **Ask before anything irreversible or visible to others**: push, force-push, history rewrites, releases, issues and pull
   requests, messages to people, deleting data, changing a repository's visibility.
3. **No secrets or private strings in git**: tokens, server names, home folders, email addresses. They belong in environment
   variables or a git-ignored file. Install the check once: `.claude/tools/pre_push_scan.sh --install`.
4. `notes/` and `.claude/hub/` are local. Never `git add -f` them.

## How to work
- **Start**: read the handover (the session start prints it), check that it still matches `git log`, sync with the remote.
  Red CI comes first: fix it, or tell the user why not, before new work.
- **One change at a time**, one commit each. Log every attempt in NOTES, revert what did nothing.
- **Prefer what exists**: settings, installed tools, upstream features and patterns before new code.
- **Tests**: a new test must fail without the change; check that once.
- **Fresh review** of every non-trivial diff by a reviewer who gets the diff command, not your reasoning. Check its
  corrections against the source before you apply them.
- **Stuck**: three failed attempts on one approach → stop, re-read the notes, search, then try something materially different.
- **Handover** at the end of a step: rewrite `notes/HANDOVER.md` (date and HEAD, state, open items with how to check each,
  timers, next command). Then the user can `/clear`; long sessions are the largest cost.
- **Timers**: whatever has to be looked at later gets a timer you set yourself (CronCreate), not a request to the user to
  remember it. Write its time and prompt under `## Timers` in the handover. In a new session compare them with CronList and
  set the missing ones again.
- **Decisions of the user** go on one page (`.claude/tools/review_page.py` where it is installed, or one message if short): each with the evidence, your
  recommendation and room for the verdict. Not scattered over several messages.
- **An idea the user accepts** is written down in the same turn: a line in `notes/PLAN.md`, or an outbox message if it is for the hub.
- **Briefs** for subagents and other sessions name commands that need no approval: single simple commands, `git add` with
  paths, no push, nothing from the `ask` list in `.claude/settings.json`.
- Steps only the user can do: one message, `HUMAN STEP`, with exact steps and how success looks. Batch them.

## Code quality
Write for a human reviewer first.
- The simplest design for the real need; no speculative options, layers or settings. Every value is defined once.
- Typed boundaries; intention-revealing names; small functions; follow the style around you.
- Fail loudly: no blanket exception handlers, no fallback that turns a failure into a plausible value. An error says what
  happened, why, and the likely fix.
- No comments that restate code, no guards for impossible cases, no single-use helpers, no tests that only assert mocks.

## Cost
- The main context is the cost: search instead of reading whole files, batch independent calls, hand bulk reading to a
  subagent on a cheaper model with an exact question.
- `.claude/tools/atlas.sh budget` before expensive steps (many subagents, long loops).
