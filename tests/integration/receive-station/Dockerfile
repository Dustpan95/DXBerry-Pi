FROM debian:trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
COPY provision /opt/dxberry
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl python3 procps jq \
 && bash -ec '. /opt/dxberry/lib/common.sh; . /opt/dxberry/lib/apps/openwebrx.sh; DXB_SHARE=/opt/dxberry/share app_openwebrx_prepare_source' \
 && apt-get update && apt-get install -y --no-install-recommends openwebrx dumphfdl dream owrx-connector satdump tigervnc-standalone-server python3-websockify novnc openbox xauth x11-utils libgl1-mesa-dri fonts-dejavu-core \
 && useradd -m bench
COPY tests/integration/receive-station/recordings.py /test-recordings.py
COPY tests/integration/receive-station/native.sh /test.sh
CMD ["/bin/bash","/test.sh"]
