#!/bin/bash
# ExecStop runs as the program user while Xvnc, Openbox and the runner are alive.
# Let the Qt main window commit the profile before systemd signals the runner.
set -u
[[ ${1:-} =~ ^(wsjtx|wsjtz)-([a-z][a-z0-9]{0,11})$ && ${MAINPID:-} =~ ^[1-9][0-9]*$ ]] || exit 0
radio=${1#*-}
label=WSJT-X
[[ $1 == wsjtz-* ]] && label=WSJT-Z
sessions=${DXB_SESSIONS_DIR:-${DXB_RUN_DIR:-/run/dxberry}/sessions}
display=$(sed -n 's/^DISPLAY_NUM=//p' "$sessions/$1.env") || exit 0
[[ $display =~ ^[0-9]+$ ]] || exit 0
export DISPLAY=":$display" XAUTHORITY="$sessions/$1.d/Xauthority"
# Wide Graph and dialogs belong to the same PID. Only close the versioned main
# window for this radio, and only if its process belongs to this session runner.
target=$(timeout 1 wmctrl -lp | awk -v r="$radio" -v label="$label" '
  $5 == label && $6 == "-" && $7 == r && $8 ~ /^v[0-9]/ {
    ++n; window=$1; pid=$3
  }
  END { if (n == 1) print window, pid }
')
read -r window pid <<< "$target"
if [[ $window =~ ^0x[[:xdigit:]]+$ && $pid =~ ^[1-9][0-9]*$ && -r /proc/$pid/status ]] &&
   [[ $(awk '$1=="PPid:" {print $2}' "/proc/$pid/status") == "$MAINPID" ]] &&
   timeout 1 wmctrl -ic "$window"; then
  for (( i=0; i<50; i++ )); do
    kill -0 "$pid" 2>/dev/null || exit 0
    sleep 0.1
  done
fi
echo "$label did not complete a normal window close; continuing session cleanup." >&2
exit 0
