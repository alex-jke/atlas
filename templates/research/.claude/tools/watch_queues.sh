#!/usr/bin/env bash
# Watches run_queue.sh queues and returns when something needs attention. Run it in the background.
#   usage: watch_queues.sh <max seconds> <ssh alias>:<queue folder> [...]     ("local:<folder>" = this machine)
# Returns with FAILED (a run ended non-zero since the start), ALL DONE, UNREACHABLE (3 polls in a row) or HEARTBEAT (time
# is up). The heartbeat matters: silence is never evidence that nothing failed.
set -u
MAX_S="${1:?usage: watch_queues.sh <max seconds> <ssh alias>:<queue folder> [...]}"
shift
[ $# -ge 1 ] || { echo "name at least one queue: <ssh alias>:<queue folder>" >&2; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"
POLL_S="${POLL_S:-600}"
MAX_UNREACHABLE=3

# shellcheck disable=SC2016  # expanded on the server
PROBE='cd "$1" || exit 3
q=$(ls *.queue queue.txt 2>/dev/null | head -1)
total=$(grep -cvE "^[[:space:]]*(#|$)" "$q" 2>/dev/null)
ended=$(awk "\$2 == \"start\" || \$2 == \"requeue\" { delete done[\$3] } \$2 == \"end\" { done[\$3] = 1 } END { n = 0; for (l in done) n++; print n }" events.txt 2>/dev/null)
failed=$(grep -cE " end .* exit [1-9]" events.txt 2>/dev/null)
echo "total=${total:-0} ended=${ended:-0} failed=${failed:-0} current=$(cut -d" " -f2 current 2>/dev/null) paused=$([ -e PAUSE ] && echo yes || echo no)"'

probe() {
  local host="${1%%:*}" folder="${1#*:}"
  if [ "$host" = local ]; then
    bash -c "$PROBE" probe "$folder" 2>&1 | tail -1
  else
    "$HERE/remote.sh" "$host" "bash -s -- $(printf '%q' "$folder")" <<<"$PROBE" 2>&1 | tail -1
  fi
}

sum() { grep -oE "$1=[0-9]+" <<<"$status" | cut -d= -f2 | awk '{ n += $1 } END { print n + 0 }'; }

start="$(date +%s)"
unreachable=0
failed_before=""
finish() { echo "$1"; echo "$status"; exit "$2"; }
while :; do
  status="$(for queue in "$@"; do echo "$queue $(probe "$queue")"; done)"
  if [ "$(grep -c 'total=' <<<"$status")" -lt $# ]; then
    unreachable=$((unreachable + 1))
    [ "$unreachable" -ge "$MAX_UNREACHABLE" ] && finish UNREACHABLE 1
  else
    unreachable=0
    failed="$(sum failed)"
    failed_before="${failed_before:-$failed}"
    [ "$failed" -gt "$failed_before" ] && finish FAILED 0
    [ "$(sum total)" -gt 0 ] && [ "$(sum ended)" -ge "$(sum total)" ] && finish "ALL DONE" 0
  fi
  [ $(($(date +%s) - start)) -ge "$MAX_S" ] && finish HEARTBEAT 0
  sleep "$POLL_S"
done
