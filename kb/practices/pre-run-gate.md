---
id: practice.pre-run-gate
kind: practice
title: Review and smoke run before a long batch
scope: public
status: trial
tiers: [L]
detect: "smoke run"
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
One review of the whole diff since the last verified run, then a run of a few steps through the complete path, including
logging and evaluation. Most lost batches fail for a reason that a few minutes would have shown.
