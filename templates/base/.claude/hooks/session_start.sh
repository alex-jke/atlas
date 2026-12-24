#!/usr/bin/env bash
# SessionStart hook: git state and the handover for a fresh session. Never fails the session.
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
if [ -f .claude/tools/session_check.sh ]; then
  bash .claude/tools/session_check.sh
elif git rev-parse --git-dir >/dev/null 2>&1; then
  echo "Git: branch $(git branch --show-current), HEAD $(git rev-parse --short HEAD 2>/dev/null || echo none)"
fi
handover=notes/HANDOVER.md
if [ -f "$handover" ]; then
  echo "Handover ($handover; a stored claim can be old: check it before you rely on it):"
  head -n 60 "$handover"
fi
exit 0
