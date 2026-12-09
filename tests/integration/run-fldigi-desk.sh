#!/bin/bash
set -eo pipefail
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d)
trap 'pulseaudio --kill || true; rm -rf "$XDG_RUNTIME_DIR"' EXIT
pulseaudio --start --exit-idle-time=-1
pactl load-module module-null-sink sink_name=RXBENCH
pactl load-module module-null-sink sink_name=NO_RADIO
export PULSE_SOURCE=RXBENCH.monitor PULSE_SINK=NO_RADIO
xvfb-run -a python3 tests/integration/test-fldigi-desk.py
