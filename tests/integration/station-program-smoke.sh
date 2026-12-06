#!/bin/bash
# On a fully provisioned Pi, run as root to check installed program windows off air.
# The guest starts in a fresh home with synthetic audio, a dummy rig and loopback only.
set -eo pipefail
if [[ ${1:-} != --guest ]]; then
  # systemd supplies CREDENTIALS_DIRECTORY inside the guest.
  # shellcheck disable=SC2016
  exec systemd-run --quiet --collect --wait --pipe \
    -p DynamicUser=yes -p PrivateDevices=yes -p PrivateNetwork=yes -p PrivateTmp=yes -p PrivateIPC=yes \
    -p ProtectSystem=strict -p ProtectHome=yes -p NoNewPrivileges=yes \
    -p 'TemporaryFileSystem=/run' -p 'InaccessiblePaths=-/boot -/var/lib/dxberry -/var/lib/dxberry-apps -/var/lib/graywolf' \
    -p "LoadCredential=smoke:$(realpath "$0")" -p RuntimeMaxSec=240 -p MemoryMax=1050M -p CPUQuota=100% \
    bash -c 'exec bash "$CREDENTIALS_DIRECTORY/smoke" --guest'
fi
[[ ! -e /dev/snd && ! -e /dev/dxberry && ! -r /var/lib/dxberry/radios.json && ! -S /run/systemd/private ]]
for tool in Xvfb xdotool pactl pulseaudio rigctld setsid; do command -v "$tool" >/dev/null || { echo "Missing test tool: $tool" >&2; exit 1; }; done
HOME=$(mktemp -d)
XDG_RUNTIME_DIR=$(mktemp -d)
export HOME XDG_RUNTIME_DIR DISPLAY=:89 DXB_APPS_HOME=$HOME DXB_LIB=/opt/dxberry/lib
export CARD=BENCH RIGCTLD=127.0.0.1:4562 PULSE_SINK=BENCH PULSE_SOURCE=BENCH.in PULSE_SERVER=unix:$XDG_RUNTIME_DIR/pulse-test
cd "$HOME"
Xvfb "$DISPLAY" -screen 0 1280x900x24 -nolisten tcp >display.log 2>&1 &
for _ in {1..60}; do [[ -S /tmp/.X11-unix/X89 ]] && break; sleep .1; done
openbox >desktop.log 2>&1 &
pulseaudio -n --daemonize=yes -L "module-native-protocol-unix socket=$XDG_RUNTIME_DIR/pulse-test auth-anonymous=1" \
  -L "module-pipe-source source_name=BENCH.in file=$HOME/samples rate=48000 channels=1 format=s16le" \
  -L "module-pipe-sink sink_name=BENCH file=$HOME/output rate=48000 channels=1 format=s16le"
python3 - <<'PY' &
import threading
import time

def feed():
    with open("samples", "wb", buffering=0) as stream:
        while True:
            stream.write(bytes(960))
            time.sleep(.01)

threading.Thread(target=feed, daemon=True).start()
with open("output", "rb", buffering=0) as stream:
    while True:
        stream.read(960)
        time.sleep(.01)
PY
rigctld -m 1 -T 127.0.0.1 -t 4562 >rig.log 2>&1 &
for module in common gps radio update apps inifile screen; do
  # shellcheck disable=SC1090
  source "$DXB_LIB/$module.sh"
done
declare -A titles=([wsjtx]='WSJT-X' [wsjtz]='WSJT-Z' [js8call]='JS8Call' [fldigi]='[Ff]ldigi' [flrig]='[Ff]lrig'
  [qsstv]='[Qq][Ss][Ss][Tt][Vv]' [mercury]='Mercury' [hfpacket]='HF APRS' [xara]='XARA HF' [varac]='VarAC')
# Read by the individual program launchers.
# shellcheck disable=SC2034
declare -A DXB_SCREEN_ENV=([VARAC_MODE]=cat [VARAC_CALL]=N1ABC [VARAC_GRID]=FN31 [VARAC_CAT]=$RIGCTLD)
mkdir -p "$HOME/.config/dxberry-xara"
echo N1ABC > "$HOME/.config/dxberry-xara/bench.call"
ready() {
  case $1 in
    pat) curl -fs --max-time 1 http://127.0.0.1:8180/ >/dev/null; return ;;
    xara) ss -Hlnt 'sport = :8300' | grep -q . || return 1 ;;
    hfpacket) ss -Hlnt 'sport = :8311' | grep -q . || return 1 ;;
    varac) ss -Hntp state established '( sport = :8300 or dport = :8300 )' | grep -F '("VarAC",' >/dev/null || return 1 ;;
  esac
  xdotool search --onlyvisible --name "${titles[$1]}" >/dev/null 2>&1
}
failed=0
for app in wsjtx wsjtz js8call fldigi flrig qsstv mercury hfpacket xara varac pat; do
  dxb_app_load "$app"
  case $app in
    hfpacket)
      file=$(app_hfpacket_settings_file bench); mkdir -p "${file%/*}"
      printf 'ADEVICE pulse null\nCHANNEL 0\nMYCALL N1ABC\nMODEM 300\nAGWPORT 0\nKISSPORT 8311\n' > "$file" ;;
    mercury)
      file=$(app_mercury_settings_file bench); mkdir -p "${file%/*}"
      printf '[main]\nsound_system = pulse\ncallsign = N1ABC\n' > "$file" ;;
    pat)
      file=$(app_pat_settings_file); mkdir -p "${file%/*}"
      pat --config "$file" mps list >/dev/null 2>&1 || true
      jq '.mycall = "N1ABC"' "$file" > pat.json && mv pat.json "$file" ;;
  esac
  mapfile -t args < <("app_${app}_command" bench 15)
  setsid "${args[@]}" >"$app.log" 2>&1 &
  pid=$!
  for _ in {1..60}; do ready "$app" && break; kill -0 "$pid" 2>/dev/null || break; sleep .25; done
  if kill -0 "$pid" 2>/dev/null && ready "$app"; then
    echo "PASS $app"
  else
    echo "FAIL $app" >&2; tail -5 "$app.log" >&2; failed=1
  fi
  kill -TERM -- "-$pid" 2>/dev/null || true
  sleep .5
  kill -KILL -- "-$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
done
exit "$failed"
