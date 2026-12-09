FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv python3-tk python3-pil.imagetk python3-gps python3-requests python3-pytest python3-wxgtk4.0 python3-yaml pulseaudio pulseaudio-utils libasound2-plugins fldigi xvfb xauth x11-utils && rm -rf /var/lib/apt/lists/*
COPY upstream /upstream
COPY provision/lib/ardop_mesh_compat.py /tmp/ardop_mesh_compat.py
RUN python3 /tmp/ardop_mesh_compat.py /upstream/ardopmesh
COPY provision/share/hrrm-requirements.txt /tmp/requirements.txt
COPY --chmod=0755 ardopcf_arm_Linux_64 /usr/local/bin/ardopcf
RUN python3 -m venv --system-site-packages /opt/hrrm && /opt/hrrm/bin/pip install --no-deps -r /tmp/requirements.txt && useradd -m bench
USER bench
