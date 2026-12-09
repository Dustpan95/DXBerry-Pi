FROM debian:trixie-slim
ADD https://github.com/la5nta/pat/releases/download/v1.0.1/pat_1.0.1_linux_arm64.deb /tmp/pat.deb
RUN echo '4c82ca496d440ee2a6a32dc50f7304a40c899cbbfbebaf300ec260820310b82f  /tmp/pat.deb' | sha256sum -c - \
 && apt-get update && apt-get install -y --no-install-recommends /tmp/pat.deb direwolf libasound2-plugins pulseaudio pulseaudio-utils python3 \
 && rm -rf /var/lib/apt/lists/* /tmp/pat.deb && useradd --create-home bench
USER bench
WORKDIR /source
ENV PYTHONPATH=/source/provision/lib PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python3","-u","tests/integration/packet-mail/native.py"]
