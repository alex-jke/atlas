---
id: practice.session-check
kind: practice
title: Read-only check at session start
scope: public
status: adopted
tiers: [M, L]
detect: "session_check|preflight"
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
Branch, distance to the remote, budget, claims on shared servers. The remote is fetched with a time limit, because a hook must
never hang a session. Do the same before work on a server: disk, GPU, login, data.
