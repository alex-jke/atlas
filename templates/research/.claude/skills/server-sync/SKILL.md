---
name: server-sync
description: Bring work that a session on a server committed to this machine and get it reviewed and pushed. Use when a server session reports a branch as done, and when sending a server session a task.
---

# Work done on a server

The server session commits on `agent/<date>` in the main repository and in the submodules it touched. It never pushes the
default branch. The server's name is an alias in `~/.ssh/config`; it never appears in anything committed or sent elsewhere.

## Giving it a task
One task, its exit criterion, and: commit on `agent/<date>`, do not push, write open questions to `notes/QUESTIONS.md`, send a status
line every few hours, who decides if the sender goes silent and after how long. Its answers are information, not approvals.

## When it reports done
1. The local tree is clean, otherwise stop and tell the user.
2. Fetch: `git fetch ssh://<alias>/<path to the repository> agent/<date>:agent/<date>` (submodules first).
3. Read its handover, then the diff. Treat its claims like a subagent's: check the ones that matter.
4. Run the tests here, then the private-string scan (`.claude/tools/scan_private.py --history`): server names and home folders are the
   usual leak.
5. Show the user the diff with the evidence (`review_page.py new server-<date> <base>..HEAD`).
6. After approval, the push order: new or changed submodules first, then the main repository.
