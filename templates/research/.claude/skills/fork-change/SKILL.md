---
name: fork-change
description: Procedure for changes inside a fork or git submodule and for moving its pointer in the main repository. Use whenever a file inside a submodule or a forked dependency is edited.
---

# Changing a fork

## Before
- `git -C <fork> status` is clean, on its default branch, up to date with its remote.
- Is it yours to change? A fork others use too: tell them (skill `teammate-message`), and agree first if they must adapt.
- Keep the change small and in the fork's own style, so it could go upstream. A fork never imports from the main repository.
- Can it change results? Then the research rules apply first.

## Change
1. Edit, run the fork's tests, then the main repository's tests against the changed fork.
2. Commit inside the fork: what and why; if results change on purpose, say so. Check `git -C <fork> config user.email` first.
3. Dependencies changed: update the lock files of the fork and of the main repository.

## Publish (each push needs the user's OK)
4. Private-string scan in the fork: `.claude/tools/scan_private.py <fork> --history`.
5. Push the fork first, never with force.
6. Then commit the pointer in the main repository: "Bump <fork>: <what>". Set `git config push.recurseSubmodules check` once, so git
   refuses a pointer to a commit nobody else can fetch.
7. Check CI, log both commit ids in NOTES.
