---
name: harness-review
description: End-of-task review of what a task cost and what it achieved, with at most one proposed change to the harness (CLAUDE.md, agents, skills, hooks, model choices). Use at the end of every larger task, before the final summary.
---

# Harness review

1. **Measure**: `.claude/tools/atlas.sh usage --days 1` (cost by agent and model, what fills the context) and
   `.claude/tools/atlas.sh budget`. Week % counts all projects of the account, so it does not measure one task.
2. **Judge** with numbers: exit criteria met or not; findings confirmed and refuted; rework; corrections by the user.
   Where did tokens go without a result (large reads, dead ends, review rounds that changed nothing)?
3. **Log** one row in `notes/HARNESS.md` → Tasks.
4. **Fill in open trials**: every change with at least 3 later rows gets a verdict, kept or reverted, with the numbers.
5. **Propose at most one change**. First search the earlier changes for the same problem: strengthen or revert before you
   add a rule. A rule that was broken twice becomes a hook or a script, not a second sentence. Say how later rows will
   show whether it worked. The user decides; record it under Changes.
6. A result other projects could use becomes a `harness-result` message (skill `hub`).
