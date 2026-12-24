#!/usr/bin/env bash
# Runs the lines of a queue file one after another. Start it in tmux, one per GPU:  run_queue.sh <queue file> [gpu index]
# Queue file: "<label> <command ...>" per line, '#' lines are skipped. You may add lines while it runs.
# Next to the queue file: logs/<label>.log per run and events.txt with "start", "end ... exit N" and "requeue" lines.
# A label runs once; a line "requeue" for it (gpu_yield.sh writes those) lets it run again.
# While a file PAUSE exists there, no new run starts. STOP ends the queue after the current run.
set -u
QUEUE_FILE="${1:?usage: run_queue.sh <queue file> [gpu index]}"
DIR="$(cd "$(dirname "$QUEUE_FILE")" && pwd)"
QUEUE_FILE="$DIR/$(basename "$QUEUE_FILE")"
[ -n "${2:-}" ] && export CUDA_VISIBLE_DEVICES="$2"
POLL_S="${POLL_S:-30}"
mkdir -p "$DIR/logs"
touch "$DIR/events.txt"
set -m  # each run gets its own process group, so gpu_yield.sh can stop it with all its children

now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

next_line() {  # the first line whose label never started, or whose last event is "requeue"
  awk 'NR == FNR { if ($2 == "start" || $2 == "requeue" || $2 == "end") last[$3] = $2; next }
       /^[[:space:]]*(#|$)/ { next }
       !($1 in last) || last[$1] == "requeue" { print; exit }' "$DIR/events.txt" "$QUEUE_FILE"
}

# awk's NR == FNR test needs a first line even in a new event file
[ -s "$DIR/events.txt" ] || echo "$(now) queue $(basename "$QUEUE_FILE")" >>"$DIR/events.txt"
while :; do
  [ -e "$DIR/STOP" ] && { echo "$(now) stopped (STOP file)"; exit 0; }
  if [ -e "$DIR/PAUSE" ]; then sleep "$POLL_S"; continue; fi
  line="$(next_line)"
  [ -n "$line" ] || { echo "$(now) queue finished"; exit 0; }
  read -r label command <<<"$line"
  [ -n "$command" ] || { echo "no command for label '$label'" >&2; exit 2; }
  echo "$(now) start $label" >>"$DIR/events.txt"
  RUN_LABEL="$label" bash -c "$command" >>"$DIR/logs/$label.log" 2>&1 </dev/null &
  pid=$!
  echo "$pid $label" >"$DIR/current"
  wait "$pid"
  code=$?
  rm -f "$DIR/current"
  if [ -e "$DIR/yield-$label" ]; then
    rm -f "$DIR/yield-$label"
    echo "$(now) requeue $label" >>"$DIR/events.txt"
  else
    echo "$(now) end $label exit $code" >>"$DIR/events.txt"
  fi
done
