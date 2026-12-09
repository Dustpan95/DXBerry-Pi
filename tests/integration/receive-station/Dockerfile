# syntax=docker/dockerfile:1.10
FROM debian:trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
COPY provision /opt/dxberry
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl python3 procps jq systemd \
 && bash -ec '. /opt/dxberry/lib/common.sh; . /opt/dxberry/lib/apps/openwebrx.sh; DXB_SHARE=/opt/dxberry/share app_openwebrx_prepare_source' \
 && apt-get update && apt-get install -y --no-install-recommends openwebrx dumphfdl dream owrx-connector satdump tigervnc-standalone-server python3-websockify novnc openbox xauth x11-utils libgl1-mesa-dri fonts-dejavu-core \
 && useradd -m bench
# Recorded off-air HFDL from sigidwiki (CC BY-SA), resampled by airframesio/xng.
ADD --checksum=sha256:759808412abae51e5ed3fb57af2a7b9602c576ac36fa9c107a1c3ba22d2f3fa1 --chmod=0644 https://raw.githubusercontent.com/airframesio/xng/0360dc65936b69562b9331a19337d4433de546af/crates/xng-mode-hfdl/tests/data/hfdl_21931khz_8s.i16 /opt/riverhead.i16
COPY tests/integration/receive-station/recordings.py /test-recordings.py
COPY tests/integration/receive-station/native.sh /test.sh
CMD ["/bin/bash","/test.sh"]
