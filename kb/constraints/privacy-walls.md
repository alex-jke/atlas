---
id: constraint.privacy-walls
kind: constraint
title: Private facts stay out of public repositories
scope: public
tags: [privacy]
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
What is in a session's context can reach a commit. So projects whose repository is, or may become, public accept only messages with
`scope: public`, and `atlas send` enforces it. Other people's data is not stored at all.
