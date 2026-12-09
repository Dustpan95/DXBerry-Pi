#!/bin/bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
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
dd if=/dev/zero of=/tmp/quiet.cs16 bs=48000 count=3 2>/dev/null
timeout 30 dumphfdl --iq-file /tmp/quiet.cs16 --sample-rate 12000 --sample-format CS16 --centerfreq 10000 10000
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
