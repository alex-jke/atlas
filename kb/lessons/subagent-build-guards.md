---
id: lesson.subagent-build-guards
kind: lesson
title: Four guards for subagents that build and test
scope: public
tags: [subagents, python]
confidence: tested
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
Set `PYTHONDONTWRITEBYTECODE=1` when you change sources to see a test fail (old byte code can fake the result), check free disk space first, never
run two installs into one environment, and stop timers and servers at the end.
