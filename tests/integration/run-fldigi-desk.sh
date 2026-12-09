#!/bin/bash
set -eo pipefail
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d)
pulseaudio --daemonize=no --exit-idle-time=-1 >"$XDG_RUNTIME_DIR/daemon.log" 2>&1 &
server=$!
cleanup() {
  kill "$server" 2>/dev/null || true
  wait "$server" || true
  rm -rf "$XDG_RUNTIME_DIR"
}
trap cleanup EXIT
for _ in {1..60}; do
  if pactl info >/dev/null 2>&1; then break; fi
  kill -0 "$server" || { cat "$XDG_RUNTIME_DIR/daemon.log"; exit 1; }
  sleep .1
done
pactl load-module module-null-sink sink_name=RXBENCH
pactl load-module module-null-sink sink_name=NO_RADIO
export PULSE_SOURCE=RXBENCH.monitor PULSE_SINK=NO_RADIO
python3 tests/integration/test-fldigi-profile.py
xvfb-run -a python3 tests/integration/test-fldigi-desk.py
