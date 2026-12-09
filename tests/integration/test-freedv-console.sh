#!/bin/bash
# Native FreeDV GUI, private PulseAudio server and isolated DSP round trip.
set -euo pipefail
export DXB_LIB="$PWD/provision/lib" RADIO=bench CARD=BENCH
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d)
export HOME
HOME=$(mktemp -d)
export DXB_APPS_HOME=$HOME
cfg="$HOME/.config/dxberry-freedv/bench/voice.conf"
mkdir -p "${cfg%/*}"
printf '[Audio]\nSquelchLevel=12\n' > "$cfg"
pulseaudio --start --exit-idle-time=-1
export PULSE_SERVER="unix:$XDG_RUNTIME_DIR/pulse/native"
trap 'pulseaudio --kill || true' EXIT
pactl load-module module-null-sink sink_name=BENCH
pactl load-module module-remap-source master=BENCH.monitor source_name=BENCH.in
# The quoted script is expanded by the child display session.
# shellcheck disable=SC2016
xvfb-run -a bash -eu -c '
  "$PWD/provision/bin/dxberry-freedv-session" &
  wrapper=$!
  trap '\''kill "$wrapper" 2>/dev/null || true'\'' EXIT
  for _ in {1..60}; do
    kill -0 "$wrapper" || { wait "$wrapper"; exit 1; }
    if xdotool search --onlyvisible --name "^FreeDV " >/dev/null; then break; fi
    sleep 1
  done
  xdotool search --onlyvisible --name "^FreeDV " >/dev/null
  grep -Fx "soundCard1InDeviceName=BENCH.in" "$1"
  grep -Fx "soundCard1OutDeviceName=FDV_SPEAKER" "$1"
  grep -Fx "soundCard2InDeviceName=none" "$1"
  grep -Fx "UseForPTT=0" "$1"
  grep -Fx "SquelchLevel=12" "$1"
  pactl list short sinks | grep -Fw FDV_SPEAKER
  window=$(xdotool search --onlyvisible --name "^FreeDV " | head -1)
  child=$(xdotool getwindowpid "$window")
  kill "$child"
  wait "$wrapper" || true
' _ "$cfg"
if pactl list short sinks | grep -Fw FDV_SPEAKER; then echo "FreeDV left its temporary speaker behind." >&2; exit 1; fi
cc -std=c99 -Wall -Werror tests/integration/freedv-voice.c -lcodec2 -o "$HOME/voice-test"
"$HOME/voice-test"
