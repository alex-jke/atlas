---
id: practice.private-string-scan
kind: practice
title: Scan for private strings before every push
scope: public
status: adopted
tiers: [S, M, L]
detect: "scan_private|pre_push_scan"
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
A git pre-push hook looks through the whole history for tokens, home folders, email addresses and your own list of terms (kept
outside the repository). Once pushed, a string must be treated as public forever.
