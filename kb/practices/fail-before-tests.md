---
id: practice.fail-before-tests
kind: practice
title: A new test must fail without the change
scope: public
status: adopted
tiers: [S, M, L]
detect: "fail without the change|fail before"
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
Take the change out once (commit it first, then revert only the source file), see the test fail, put it back. A test that
passes either way proves nothing.
