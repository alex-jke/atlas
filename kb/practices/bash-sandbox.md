---
id: practice.bash-sandbox
kind: practice
title: Claude Code's Bash sandbox with narrow rules
scope: public
status: trial
tiers: [L]
detect: "autoAllowBashIfSandboxed"
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
Fewer permission prompts, because commands can only write to the project and reach listed hosts. Expect some work at first:
tools that need the keychain or another folder must be excluded or allowed. See `lesson.sandbox-excluded-bare`.
