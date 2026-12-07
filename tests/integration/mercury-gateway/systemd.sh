#!/bin/bash
# The normal station paths below must be vacant on this disposable Actions VM.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && $EUID == 0 ]]
unit=dxberry-mercury-gateway@bench.service
parent=dxberry-screen@mercurygw-bench.service
base=/run/systemd/system
template=$base/dxberry-mercury-gateway@.service
home=/var/lib/dxberry-apps
sessions=/run/dxberry/sessions
dir=$sessions/mercurygw-bench.d
for path in /opt/dxberry /run/dxberry "$home" "$template" "$base/$parent"; do [[ ! -e $path ]]; done
if getent passwd dxbapps || getent group dxbscreen || getent group dxbapps; then exit 1; fi
command -v socat >/dev/null || { apt-get update -qq && apt-get install -y socat; }
cleanup() {
  systemctl stop "$parent" "$unit" >/dev/null 2>&1 || true
  rm -f -- "$template" "$base/$parent"
  systemctl daemon-reload
  userdel dxbapps || true
  groupdel dxbscreen || true
  rm -rf -- /opt/dxberry /run/dxberry "$home"
}
trap cleanup EXIT
groupadd --system dxbscreen
useradd --system --user-group --home-dir "$home" --groups dxbscreen dxbapps
install -d /opt/dxberry/lib
install -m 644 provision/lib/mercury_gateway*.py /opt/dxberry/lib/
data=$home/.local/share/dxberry-gateway/bench
mkdir -p "$data" "$dir" "$home/.config/dxberry-mercury"
printf '[main]\ncallsign=EXISTING\n' >"$home/.config/dxberry-mercury/bench.ini"
before=$(sha256sum "$home/.config/dxberry-mercury/bench.ini")
cp provision/templates/dxberry-mercury-gateway@.service "$template"
cat >"$sessions/mercurygw-bench.env" <<'ENV'
APP=mercurygw
RADIO=bench
GW_PTT=true
ENV
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=provision/lib python3 - "$data/profile.json" <<'PY'
import datetime,json,sys
from mercury_gateway import DEFAULT
start,end=("02:00","02:01") if datetime.datetime.now(datetime.timezone.utc).hour==1 else ("01:00","01:01")
with open(sys.argv[1],"w") as f:
    json.dump(dict(DEFAULT,callsign="W1XYZ",grid="FN31",frequency=10135000,revision=1,start=start,end=end),f)
PY
chown -R dxbapps:dxbapps "$home" "$dir"
cat >"$base/$parent" <<EOF
[Unit]
Wants=$unit
[Service]
ExecStart=/bin/sleep infinity
EOF
systemctl daemon-reload
systemd-analyze verify "$template" "$base/$parent"
systemctl start "$parent"
ready() {
  local pid
  for _ in {1..45}; do
    pid=$(systemctl show "$unit" -p MainPID --value)
    if [[ $pid -gt 0 && $pid != "${1:-0}" ]] && jq -e '.state=="Outside operating schedule"' "$dir/gateway.json" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  journalctl -u "$unit" --no-pager -n 35
  return 1
}
ready
pid=$(systemctl show "$unit" -p MainPID --value)
[[ $(readlink "/proc/$pid/ns/net") != "$(readlink /proc/1/ns/net)" ]]
[[ ! -e /proc/$pid/root/dev/snd ]]
kill -KILL "$pid"
rm -f -- "$dir/gateway.json"
ready "$pid"
systemctl stop "$parent"
for _ in {1..12}; do systemctl is-active --quiet "$unit" || break; sleep 1; done
if systemctl is-active --quiet "$unit"; then exit 1; fi
[[ $(sha256sum "$home/.config/dxberry-mercury/bench.ini") == "$before" ]]
echo "Gateway unit recovered under systemd, stayed isolated, and stopped with its radio session."
