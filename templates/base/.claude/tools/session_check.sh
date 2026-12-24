#!/usr/bin/env bash
# Session start check: fetch (time-limited, never prompts), git state against the remote branch, CI, budget, own board claims.
# SessionStart hooks run outside the agent's sandbox, so the fetch can use your credentials. Never fails the session.
LIMIT_S="${LIMIT_S:-8}"
ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "Session check: not a git repository"; exit 0; }
cd "$ROOT" || exit 0

# A hard time limit without `timeout`, which macOS does not have. 142 = 128 + SIGALRM.
limited() { perl -e 'alarm shift; exec @ARGV' "$LIMIT_S" "$@"; }

# Output goes to a file, not a pipe: a helper that outlives the killed git would keep a pipe open and hang the hook.
log="$(mktemp "${TMPDIR:-/tmp}/session_check.XXXXXX")"
trap 'rm -f "$log"' EXIT

branch="$(git branch --show-current)"
echo "Git: branch ${branch:-detached}, HEAD $(git rev-parse --short HEAD 2>/dev/null || echo none), modified tracked files: $(git status --porcelain --untracked-files=no | wc -l | tr -d ' ')"
if git remote get-url origin >/dev/null 2>&1; then
  GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="ssh -o BatchMode=yes" limited git fetch --quiet origin >"$log" 2>&1
  case $? in
    0) fetch="fetched just now" ;;
    142) fetch="fetch timed out, counts are from the last fetch" ;;
    *) fetch="fetch failed: $(tail -n 1 "$log"); counts are from the last fetch" ;;
  esac
  upstream="origin/${branch:-{{DEFAULT_BRANCH}}}"
  git rev-parse --verify --quiet "$upstream" >/dev/null || upstream="origin/{{DEFAULT_BRANCH}}"
  behind="$(git rev-list --count "HEAD..$upstream" 2>/dev/null || echo '?')"
  echo "  against $upstream: behind $behind, ahead $(git rev-list --count "$upstream..HEAD" 2>/dev/null || echo '?') ($fetch)"
  if [ "$behind" != "?" ] && [ "$behind" -gt 0 ]; then
    echo "  behind the remote: tell the user, then git pull --ff-only, only with nothing modified"
  fi
fi
# CI of the newest commit that has runs. Only GitHub Actions; needs a logged-in gh.
if [ -d .github/workflows ] && command -v gh >/dev/null 2>&1; then
  ci_branch="${upstream#origin/}"
  # shellcheck disable=SC2016  # $new is jq's
  failed='(.[0].headSha) as $new | map(select(.headSha == $new)) | if length == 0 then "none"
    elif any(.conclusion == "failure" or .conclusion == "timed_out" or .conclusion == "startup_failure") then
      "RED: " + (map(select(.conclusion == "failure" or .conclusion == "timed_out" or .conclusion == "startup_failure") | .workflowName) | unique | join(", "))
    elif any(.status != "completed") then "running" else "ok" end'
  if GH_PROMPT_DISABLED=1 limited gh run list --branch "${ci_branch:-{{DEFAULT_BRANCH}}}" --limit 20 \
      --json headSha,status,conclusion,workflowName --jq "$failed" >"$log" 2>/dev/null; then
    ci="$(tail -n 1 "$log")"
    case "$ci" in
      RED*) echo "CI on ${ci_branch:-{{DEFAULT_BRANCH}}}: $ci. Red CI first: fix it or tell the user before new work" ;;
      none | "") ;;
      *) echo "CI on ${ci_branch:-{{DEFAULT_BRANCH}}}: $ci" ;;
    esac
  else
    echo "CI: unknown (gh gave no answer)"
  fi
fi
if limited .claude/tools/atlas.sh budget --short >"$log" 2>/dev/null; then
  echo "Budget: $(tail -n 1 "$log")"
fi
if limited .claude/tools/atlas.sh board list >"$log" 2>/dev/null && ! grep -q "no active claims" "$log"; then
  echo "Shared servers:"
  cat "$log"
fi
exit 0
