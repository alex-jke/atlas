---
id: lesson.macos-background-folders
kind: lesson
title: macOS keeps background jobs out of Documents, Desktop and Downloads
scope: public
tags: [macos, launchd]
confidence: tested
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
A launchd job that runs a script there through bash fails with "Operation not permitted". Keep the code elsewhere, or start it
through a small compiled launcher (`atlas schedule` does that). Read the log after the first run.
