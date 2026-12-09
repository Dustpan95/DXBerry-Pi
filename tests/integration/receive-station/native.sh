#!/bin/bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
source /opt/dxberry/lib/apps/openwebrx.sh
guard=$(_openwebrx_install_guard)
grep -Fx "ConditionPathExists=!$guard" "$guard"
# An offline Debian root has no running systemd manager. Its native systemctl
# still operates on the real enablement links created during package install.
receiver_systemctl() {
  if [[ $1 == daemon-reload ]]; then return 0; fi
  systemctl "$@"
}
DXB_SYSTEMCTL=receiver_systemctl _openwebrx_finish_install
test ! -e "$guard"
if systemctl is-enabled --quiet openwebrx.service; then exit 1; fi
systemctl enable openwebrx.service
DXB_SYSTEMCTL=receiver_systemctl _openwebrx_finish_install
systemctl is-enabled --quiet openwebrx.service
runuser -u openwebrx -- python3 - <<'PY'
from owrx.config.core import CoreConfig
from owrx.feature import FeatureDetector
CoreConfig.load()
core = CoreConfig()
assert core.get_web_bind_address() == "127.0.0.1"
features = FeatureDetector()
assert features.is_available("hfdl") and features.is_available("drm")
PY
runuser -u openwebrx -- openwebrx >/tmp/hf.log 2>&1 &
for ((i=0; i<80; i++)); do
  if curl -fsS http://127.0.0.1:8073/ >/tmp/receiver.html 2>/dev/null; then break; fi
  sleep .25
done
grep -qi openwebrx /tmp/receiver.html || { cat /tmp/hf.log; exit 1; }
runuser -u bench -- python3 -u /test-recordings.py
install -d -o bench -g bench -m 0700 /tmp/satellite
runuser -u bench -- env HOME=/home/bench XDG_RUNTIME_DIR=/tmp/satellite LIBGL_ALWAYS_SOFTWARE=1 /opt/dxberry/bin/dxberry-satellite >/tmp/satellite.log 2>&1 &
sat=$!
for ((i=0; i<120; i++)); do
  if runuser -u bench -- env DISPLAY=:105 XAUTHORITY=/tmp/satellite/authority xwininfo -root -tree 2>/dev/null | grep -i 'satdump' >/dev/null; then break; fi
  kill -0 "$sat" || { cat /tmp/satellite.log; exit 1; }
  sleep .25
done
runuser -u bench -- env DISPLAY=:105 XAUTHORITY=/tmp/satellite/authority xwininfo -root -tree | grep -i satdump || { cat /tmp/satellite.log; exit 1; }
python3 - <<'PY'
import socket
from websockify import websocket
client = websocket.WebSocket()
client.connect("ws://127.0.0.1:8605/websockify")
assert client.recvmsg().startswith(b"RFB ")
client.close()
PY
echo 'ARM64 HFDL, DRM, HF receiver web service, satellite desktop and RFB WebSocket passed.'
