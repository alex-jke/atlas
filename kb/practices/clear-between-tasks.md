---
id: practice.clear-between-tasks
kind: practice
title: A fresh session for each task
scope: public
status: adopted
tiers: [S, M, L]
detect: "/clear"
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
Every call re-reads the whole context, so a long session makes each small step expensive. Hand over and /clear between tasks and
after a long break. A hook (`context_nudge.py`) says when the context is large.
