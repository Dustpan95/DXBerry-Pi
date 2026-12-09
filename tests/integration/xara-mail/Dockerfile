FROM debian:trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
COPY pat.deb /tmp/pat.deb
RUN echo '4c82ca496d440ee2a6a32dc50f7304a40c899cbbfbebaf300ec260820310b82f  /tmp/pat.deb' | sha256sum -c - \
 && apt-get update && apt-get install -y --no-install-recommends /tmp/pat.deb linux-image-arm64 initramfs-tools kmod libpulse0 libasound2t64 python3 iproute2 passwd util-linux \
 && rm -rf /var/lib/apt/lists/* /tmp/pat.deb && useradd --create-home --groups audio bench
COPY --chmod=755 xara /opt/xara
COPY provision/lib/winlink_transport.py /source/provision/lib/
COPY tests/integration/packet-mail/native.py /source/tests/integration/packet-mail/
COPY --chmod=755 tests/integration/xara-mail/guest.sh /bench-init
