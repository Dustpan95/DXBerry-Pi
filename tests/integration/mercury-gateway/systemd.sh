#!/bin/bash
# Exercise the shipped unit in the disposable hosted VM, with its own Debian root.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && $EUID == 0 ]]
root=$(mktemp -d /var/tmp/dxberry-gateway-ci.XXXXXXXX)
unit=dxberry-mercury-gateway@mercurygw-bench.service
parent=dxberry-screen@mercurygw-bench.service
base=/run/systemd/system
template=$base/dxberry-mercury-gateway@.service
[[ ! -e $template && ! -e $base/$parent && ! -e $base/$unit.d ]]
id=$(docker create dxberry-mercury-gateway)
cleanup() {
  systemctl stop "$parent" "$unit" >/dev/null 2>&1 || true
  docker rm "$id" >/dev/null
  rm -f -- "$template" "$base/$parent" "$base/$unit.d/test.conf"
  rmdir "$base/$unit.d"
  systemctl daemon-reload
  rm -rf -- "$root"
}
trap cleanup EXIT
mkdir "$root/os"
docker export "$id" | tar -xpf - -C "$root/os"
home=$root/os/var/lib/dxberry-apps
data=$home/.local/share/dxberry-gateway/bench
sessions=$root/os/run/dxberry/sessions
dir=$sessions/mercurygw-bench.d
mkdir -p "$data" "$dir" "$home/.config/dxberry-mercury" "$base/$unit.d"
printf '[main]\ncallsign=EXISTING\n' >"$home/.config/dxberry-mercury/bench.ini"
before=$(sha256sum "$home/.config/dxberry-mercury/bench.ini")
cp provision/templates/dxberry-mercury-gateway@.service "$template"
cat >"$root/session.env" <<'ENV'
APP=mercurygw
RADIO=bench
GW_PTT=true
ENV
PYTHONPATH=provision/lib python3 - "$data/profile.json" <<'PY'
import datetime,json,sys
from mercury_gateway import DEFAULT
start,end=("02:00","02:01") if datetime.datetime.now(datetime.timezone.utc).hour==1 else ("01:00","01:01")
with open(sys.argv[1],"w") as f:
    json.dump(dict(DEFAULT,callsign="W1XYZ",grid="FN31",frequency=10135000,revision=1,start=start,end=end),f)
PY
chown -R 65534:65534 "$home" "$dir"
cat >"$base/$unit.d/test.conf" <<EOF
[Service]
RootDirectory=$root/os
MountAPIVFS=yes
User=nobody
Group=nogroup
SupplementaryGroups=
Environment=HOME=/var/lib/dxberry-apps
EnvironmentFile=
EnvironmentFile=$root/session.env
BindPaths=$sessions:/run/dxberry/sessions
EOF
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
  local p
  for _ in {1..45}; do
    p=$(systemctl show "$unit" -p MainPID --value)
    if [[ $p -gt 0 && $p != "${1:-0}" ]] && jq -e '.state=="Outside operating schedule"' "$dir/gateway.json" >/dev/null 2>&1; then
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
ready "$pid"
systemctl stop "$parent"
for _ in {1..12}; do systemctl is-active --quiet "$unit" || break; sleep 1; done
if systemctl is-active --quiet "$unit"; then exit 1; fi
[[ $(sha256sum "$home/.config/dxberry-mercury/bench.ini") == "$before" ]]
echo "Gateway unit recovered under systemd, stayed isolated, and stopped with its radio session."
