#!/usr/bin/env bash
# Runs the Atlas CLI from inside a project: ATLAS_HOME, the folder in .claude/atlas-path, or `atlas` on the PATH.
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
home="${ATLAS_HOME:-$(cat "$here/atlas-path" 2>/dev/null)}"
if [ -x "$home/bin/atlas" ]; then
  exec "$home/bin/atlas" "$@"
elif command -v atlas >/dev/null 2>&1; then
  exec atlas "$@"
fi
echo "Atlas is not installed on this machine; the project works without it, only this command does not." >&2
exit 127
