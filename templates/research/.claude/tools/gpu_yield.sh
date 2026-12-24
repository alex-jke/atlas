#!/usr/bin/env bash
# Makes room on a shared GPU: runs next to run_queue.sh on the server, in its own tmux window.
#   usage: gpu_yield.sh <queue folder> <gpu index>
# Someone else's process on the GPU: our run is stopped (TERM, then KILL) and queued again, and the queue pauses.
# After COOLDOWN_MIN minutes without other people the queue goes on. A PAUSE file written by hand is never removed.
# With PAUSE_ON_LOGIN=1 an active login of someone else already pauses the queue (a current run finishes).
# Your runs must be able to start again (checkpoints), or lose at most what you accept to lose.
set -u
DIR="$(cd "${1:?usage: gpu_yield.sh <queue folder> <gpu index>}" && pwd)"
GPU="${2:?usage: gpu_yield.sh <queue folder> <gpu index>}"
ME="$(id -un)"
INTERVAL_S="${INTERVAL_S:-60}"
COOLDOWN_MIN="${COOLDOWN_MIN:-30}"
ACTIVE_MIN="${ACTIVE_MIN:-30}"
KILL_AFTER_S="${KILL_AFTER_S:-60}"
MARK="gpu-yield"
command -v nvidia-smi >/dev/null || { echo "nvidia-smi not found: run this on the GPU server" >&2; exit 2; }

say() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $*" | tee -a "$DIR/gpu-yield.log"; }

others_on_gpu() {
  local pid user
  nvidia-smi --id="$GPU" --query-compute-apps=pid --format=csv,noheader 2>/dev/null | while read -r pid; do
    user="$(ps -o user= -p "$pid" 2>/dev/null | tr -d ' ')"
    [ -n "$user" ] && [ "$user" != "$ME" ] && echo "$user"
  done | sort -u | tr '\n' ' '
}

active_logins() {  # people whose session had input within ACTIVE_MIN minutes; long idle shells do not count
  [ "${PAUSE_ON_LOGIN:-0}" = 1 ] || return 0
  who -u | awk -v me="$ME" -v limit="$ACTIVE_MIN" '$1 != me {
    for (i = 3; i <= NF; i++) if ($i == "." || $i == "old" || $i ~ /^[0-9]+:[0-9]+$/) idle = $i
    if (idle == "old") next
    minutes = 0
    if (idle != ".") { split(idle, t, ":"); minutes = t[1] * 60 + t[2] }
    if (minutes < limit) print $1 }' | sort -u | tr '\n' ' '
}

stop_our_run() {
  local pid label waited=0
  read -r pid label <"$DIR/current" 2>/dev/null || return 0
  touch "$DIR/yield-$label"  # run_queue.sh turns this into a "requeue" event
  say "stopping our run $label"
  kill -TERM -- "-$pid" 2>/dev/null
  while kill -0 -- "-$pid" 2>/dev/null && [ "$waited" -lt "$KILL_AFTER_S" ]; do sleep 1; waited=$((waited + 1)); done
  kill -KILL -- "-$pid" 2>/dev/null
}

last_seen=0
say "watching GPU $GPU for $ME"
while [ ! -e "$DIR/STOP" ]; do
  gpu_users="$(others_on_gpu)"
  logins="$(active_logins)"
  if [ -n "$gpu_users$logins" ]; then
    last_seen="$(date +%s)"
    [ -e "$DIR/PAUSE" ] || { echo "$MARK" >"$DIR/PAUSE"; say "paused: on the GPU: ${gpu_users:-nobody}; logged in: ${logins:-not checked or nobody}"; }
    [ -n "$gpu_users" ] && stop_our_run
  elif [ "$(cat "$DIR/PAUSE" 2>/dev/null)" = "$MARK" ] && [ $(($(date +%s) - last_seen)) -ge $((COOLDOWN_MIN * 60)) ]; then
    rm -f "$DIR/PAUSE"
    say "queue goes on"
  fi
  sleep "$INTERVAL_S"
done
say "stopped (STOP file)"
