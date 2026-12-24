---
id: lesson.main-context-is-the-cost
kind: lesson
title: The main context is the largest cost
scope: public
tags: [tokens, context]
confidence: tested
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
Cost is roughly context size times number of calls. One large file or error dump read early is paid for again at every later
call. Search instead of reading whole files, cut long outputs, give bulk reading to a subagent, and finish a session before it is
huge. Small finishing edits at the peak of the context are among the most expensive ones.
