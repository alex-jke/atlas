---
id: lesson.tmux-exact-names
kind: lesson
title: tmux matches session names by prefix
scope: public
tags: [tmux, queues]
confidence: reported
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
`tmux has-session -t run` also matches `run2`. Use `-t "=run"`. And a waiting loop must never test for the session it runs in.
