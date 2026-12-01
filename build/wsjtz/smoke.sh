#!/bin/bash
set -eu
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d)
pulseaudio -D --exit-idle-time=-1
pactl load-module module-null-sink sink_name=fixture >/dev/null
pactl set-default-sink fixture
pactl set-default-source fixture.monitor
openbox >/dev/null 2>&1 &
mkdir -p "$HOME/.config"
printf '[Configuration]\nMyCall=N0CALL\nMyGrid=AA00aa\nRig=None\nSoundInName=fixture.monitor\nSoundOutName=fixture\nAcceptUDPRequests=false\n' > "$HOME/.config/WSJT-Z - fixture.ini"
startup=()
[[ $1 == manual ]] || startup+=("--startup-mode=$1")
[[ $1 != auto-call ]] || startup+=(--digital-mode=FT4 --band=20m)
if [[ $1 == manual ]]; then
    export RIGCTLD=127.0.0.1:24532
    startup+=("--radio-levels=RFPOWER=25,RF=60,AF=45,SQL=12")
fi
wsjtz --rig-name=fixture "${startup[@]}" >/tmp/wsjtz-gui.log 2>&1 &
pid=$!
welcomed=false
for ((i=0; i<120; i++)); do
    if [[ $welcomed == false ]]; then
        # Upstream opens its About dialog once, before showing the main window.
        intro=$(wmctrl -lp | awk -v pid="$pid" '$3==pid && $5=="WSJT-Z" && $6=="-" && $7=="fixture" && NF==7 {print $1; exit}')
        if [[ -n $intro ]] && xprop -id "$intro" _NET_WM_WINDOW_TYPE | grep -q '_NET_WM_WINDOW_TYPE_DIALOG'; then
            wmctrl -ia "$intro"
            xdotool key Return
            welcomed=true
        fi
    fi
    window=$(wmctrl -lp | awk -v pid="$pid" '$3==pid && $5=="WSJT-Z" && $7=="fixture" && $8~/^v[0-9]/ {print $1; exit}')
    if [[ $1 == manual ]] && ! grep -q 'SQL confirmed at 12%' /tmp/wsjtz-gui.log; then window=''; fi
    if [[ -n $window ]]; then
        wmctrl -ic "$window"
        for ((j=0; j<40; j++)); do kill -0 "$pid" 2>/dev/null || break; sleep 0.25; done
        kill -0 "$pid" 2>/dev/null && break
        wait "$pid"
        grep -q '^\[MainWindow\]' "$HOME/.config/WSJT-Z - fixture.ini"
        grep -q '^infoMessageShown12-2024=true' "$HOME/.config/WSJT-Z - fixture.ini"
        if [[ $1 == manual ]]; then
            ! grep -q 'WSJT-Z startup mode selected:' /tmp/wsjtz-gui.log || exit 1
        else
            grep -Fxq "WSJT-Z startup mode selected: $1" /tmp/wsjtz-gui.log
        fi
        if [[ $1 == auto-call ]]; then
            grep -Eq '^WSJT-Z operating profile selected: FT4 20m 14[0-9]{6}$' /tmp/wsjtz-gui.log
        fi
        exit 0
    fi
    kill -0 "$pid" || break
    sleep 0.5
done
cat /tmp/wsjtz-gui.log >&2
wmctrl -lp >&2
for w in $(wmctrl -lp | awk '{print $1}'); do
    xprop -id "$w" _NET_WM_WINDOW_TYPE WM_CLASS >&2
done
find "$HOME/.local/share" -name 'wsjtx_syslog*.log' -exec tail -30 {} \; >&2
exit 1
