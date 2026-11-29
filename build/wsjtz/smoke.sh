#!/bin/bash
set -eu
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d)
pulseaudio -D --exit-idle-time=-1
openbox >/dev/null 2>&1 &
mkdir -p "$HOME/.config"
printf '[Configuration]\nMyCall=N0CALL\nMyGrid=AA00aa\nRig=None\nAcceptUDPRequests=false\n' > "$HOME/.config/WSJT-Z - fixture.ini"
wsjtz --rig-name=fixture >/tmp/wsjtz-gui.log 2>&1 &
pid=$!
for ((i=0; i<120; i++)); do
    window=$(wmctrl -lp | awk -v pid="$pid" '$3==pid && $5=="WSJT-Z" && $7=="fixture" && $8~/^v[0-9]/ {print $1; exit}')
    if [[ -n $window ]]; then
        wmctrl -ic "$window"
        wait "$pid"
        grep -q '^\[MainWindow\]' "$HOME/.config/WSJT-Z - fixture.ini"
        exit 0
    fi
    kill -0 "$pid" || break
    sleep 0.5
done
cat /tmp/wsjtz-gui.log >&2
wmctrl -lp >&2
exit 1
