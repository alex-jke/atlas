#!/usr/bin/env bash
# Git pre-push hook: blocks a push when the history holds private strings that nobody accepted.
#   install:  .claude/tools/pre_push_scan.sh --install
# Your own terms (server names, internal project names, colleagues), one regex per line: <git dir>/info/private-terms
# Accepted findings, one printed line each: <git dir>/info/known-private-hits. Neither file is ever pushed.
set -u
self="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(git rev-parse --show-toplevel)" || exit 1
git_dir="$(cd "$repo" && cd "$(git rev-parse --git-common-dir)" && pwd)"

if [ "${1:-}" = "--install" ]; then
  hook="$git_dir/hooks/pre-push"
  if [ -e "$hook" ]; then
    echo "$hook exists; add this line to it yourself: bash \"$self/pre_push_scan.sh\"" >&2
    exit 1
  fi
  mkdir -p "$git_dir/hooks" "$git_dir/info"
  # A small script, not a symlink: git runs a linked hook under the link's path and the scanner would not be found.
  printf '#!/usr/bin/env bash\nexec bash "%s/pre_push_scan.sh"\n' "$self" >"$hook"
  chmod +x "$hook"
  touch "$git_dir/info/private-terms" "$git_dir/info/known-private-hits"
  echo "installed $hook; add your own terms to $git_dir/info/private-terms"
  exit 0
fi

if ! python3 -I "$self/scan_private.py" "$repo" --history; then
  echo "pre-push: private strings in the history (or the scan failed). Remove them before pushing." >&2
  echo "If a finding is fine, add its line to $git_dir/info/known-private-hits. Do not use --no-verify." >&2
  exit 1
fi
