---
id: lesson.commit-trailers
kind: lesson
title: Commit trailers are a setting, not a matter of prose
scope: public
tags: [claude-code, git]
confidence: tested
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
If a project wants no AI trailer in commits, set `"attribution": {"commit": "", "pr": ""}` in its `.claude/settings.json`. Whether AI use is declared elsewhere is
the project's decision.
