#!/bin/bash
# The test container has its own X socket namespace and no external network.
set -euo pipefail
export DISPLAY=:91
echo "Starting isolated X display for $1"
Xvfb "$DISPLAY" -screen 0 1280x800x24 -nolisten tcp -ac &
display_pid=$!
cleanup() {
  kill "$display_pid" 2>/dev/null || true
  wait "$display_pid" 2>/dev/null || true
}
trap cleanup EXIT
for ((i=0;i<100;i++)); do
  kill -0 "$display_pid"
  [[ -S /tmp/.X11-unix/X91 ]] && break
  sleep 0.1
done
test -S /tmp/.X11-unix/X91
echo "Display ready. Running $1"
timeout --kill-after=5 400 python3 -u "$@"
