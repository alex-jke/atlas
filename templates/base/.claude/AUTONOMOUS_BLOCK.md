# Working alone for some hours

The user is away; the agent works on a branch and hands everything over as one reviewable package.

## Before the user leaves
1. Sync with the remote, check the budget (`.claude/tools/atlas.sh budget`).
2. Ask everything in one round: scope, priorities, what to deliver, how much budget may be used.
3. Write `notes/block_<date>.md`: rules, end time, budget, queue, open decisions, log.
4. Set a wake-up (every 20 to 30 minutes, session-only), so the session never sits idle by accident. Each wake-up reads the
   block file, checks the budget and continues the queue.

## During the block
- Branch `agent/<date>`, one commit per change, nothing pushed, never on `{{DEFAULT_BRANCH}}`.
- Questions go to `notes/QUESTIONS.md` with the default you continue with; no dialog that waits for an answer.
- What needs the user's approval is prepared (diff, evidence, recommendation), not done.
- At most one writer per checkout at a time. A writer is anything that edits files, changes git state or installs packages,
  also a reviewer who runs a build. Everything parallel to it only reads.
- Over budget pace: first drop optional reviews, then use cheaper models, then pause until the limit resets.
- Log each step when it lands, not at the end.
- A long run with nothing else to do: check it by one script call per wake-up that also confirms the process is alive, and
  wake up less often. Silence is never evidence that nothing failed.

## At the end
Full test run, private-string scan (`.claude/tools/scan_private.py --history`), a summary with every change, its evidence, what
was not verified and the open decisions, then the harness review and the handover. The user approves before anything is
pushed or merged.
