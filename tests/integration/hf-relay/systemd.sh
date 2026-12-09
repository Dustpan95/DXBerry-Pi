#!/usr/bin/env bash
# Exercise the production service and its ownership dependency on a disposable ARM64 runner.
set -euo pipefail
[[ $EUID == 0 && ${GITHUB_ACTIONS:-} == true && -d /run/systemd/system ]]
unit=dxberry-hfrelay@bench.service
parent=dxberry-screen@hfpacket-bench.service
groupadd --system dxbapps
useradd --system --gid dxbapps --create-home --home-dir /var/lib/dxberry-apps dxbapps
apt-get install -y ./dist/hfrelay_*_arm64.deb
install -Dm644 provision/lib/hfrelay.py /opt/dxberry/lib/hfrelay.py
install -Dm644 provision/templates/dxberry-hfrelay@.service /run/systemd/system/dxberry-hfrelay@.service
cat > "/run/systemd/system/$parent" <<'EOF'
[Service]
ExecStart=/usr/bin/python3 /run/dxberry-bench-kiss.py
User=dxbapps
EOF
cat > /run/dxberry-bench-kiss.py <<'PY'
import socket
with socket.socket() as server:
    server.bind(("127.0.0.1",8311))
    server.listen()
    while True:
        client,_=server.accept()
        with client:
            if client.recv(8192):
                raise RuntimeError("The monitor wrote data to the TNC.")
PY
cleanup() { systemctl stop "$unit" "$parent" || true; }
trap cleanup EXIT
systemctl daemon-reload
systemd-analyze verify "/run/systemd/system/$parent" /run/systemd/system/dxberry-hfrelay@.service
operator() {
  runuser -u dxbapps -- env HOME=/var/lib/dxberry-apps HFRELAY_CALL=N0LAB-2 HFRELAY_OWNER=hfpacket \
    HFRELAY_ACTIVE=true HFRELAY_PACKET_RUNNING=true python3 /opt/dxberry/lib/hfrelay.py "$1" bench
}
operator prepare <<< '{"transmit":false,"relay":false}'
if systemctl start "$unit"; then echo 'Relay started without an active packet owner.' >&2; exit 1; fi
if systemctl is-active --quiet "$parent"; then echo 'Starting the relay pulled in the packet program.' >&2; exit 1; fi
systemctl start "$parent"
for ((i=0;i<50;i++)); do
  if ss -Hlt '( sport = :8311 )' | grep -q .; then break; fi
  sleep .1
done
systemctl set-property --runtime "$parent" IPAddressAllow=localhost IPAddressDeny=any
systemctl start "$unit"
ready=false
for ((i=0;i<60;i++)); do
  if operator status | jq -e '.running and .connected and (.transmit|not) and (.relay|not)' >/dev/null; then
    ready=true; break
  fi
  sleep .25
done
if [[ $ready != true ]]; then journalctl -u "$unit" --no-pager -n 15; exit 1; fi
systemctl stop "$parent"
if systemctl is-active --quiet "$unit"; then echo 'Relay remained connected after releasing the packet owner.' >&2; exit 1; fi
echo 'The native station monitored the active TNC and stopped with its owning session.'
