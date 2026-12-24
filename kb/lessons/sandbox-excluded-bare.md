---
id: lesson.sandbox-excluded-bare
kind: lesson
title: Commands excluded from the sandbox must stand alone
scope: public
tags: [claude-code, sandbox]
confidence: tested
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
`gh ...` or `git push ...` leaves the sandbox only when the command starts with it and has no pipe, redirect, `cd ... &&` or
`$(...)`. Otherwise it runs inside and fails on the keychain or the network.
