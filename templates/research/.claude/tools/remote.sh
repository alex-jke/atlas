#!/usr/bin/env bash
# Runs a command on a server over SSH without ever prompting. Names, users and keys live in ~/.ssh/config, not here.
#   usage: remote.sh <ssh alias> <command ...>      e.g. remote.sh gpu1 'nvidia-smi'
# Inside Claude Code's sandbox the connection goes through the sandbox proxy, if the host is in its allowed domains.
set -euo pipefail
[ $# -ge 2 ] || { echo "usage: $0 <ssh alias> <command ...>" >&2; exit 2; }
server="$1"
shift
options=(-o BatchMode=yes -o ConnectTimeout=15)
if [ -n "${SRT_SSH_PROXY_COMMAND:-}" ]; then
  options+=(-o "ProxyCommand=/bin/sh -c 'eval \"\$SRT_SSH_PROXY_COMMAND\"' sh '%h' %p" -o ControlMaster=no -o ControlPath=none)
fi
exec ssh "${options[@]}" "$server" "$@"
