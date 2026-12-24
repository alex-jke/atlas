---
id: practice.run-queue
kind: practice
title: Queue runner and watcher for experiments
scope: public
status: trial
tiers: [L]
detect: "run_queue|watch_queues"
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
A script starts one run after another and logs start, end and exit code; a second one reports failures and also sends a sign of
life. Chained terminal commands written by hand fail silently.
