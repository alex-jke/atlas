---
id: practice.handover
kind: practice
title: Handover file, printed at the start of the next session
scope: public
status: adopted
tiers: [S, M, L]
detect: "HANDOVER"
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
Before /clear or the end of a session, rewrite `notes/HANDOVER.md`: date and HEAD, state, open items with how to check each,
next command. A SessionStart hook prints it. The new session compares it with `git log` before it relies on it.
