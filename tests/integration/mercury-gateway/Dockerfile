FROM debian:trixie-slim
COPY provision/share/hermes-archive.asc /usr/share/keyrings/dxberry-hermes.asc
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates \
 && printf 'deb [arch=arm64 signed-by=/usr/share/keyrings/dxberry-hermes.asc] https://debian.hermes.radio/hermes trixie main\n' > /etc/apt/sources.list.d/hermes.list \
 && printf 'Package: mercury\nPin: origin debian.hermes.radio\nPin-Priority: 500\n\nPackage: *\nPin: origin debian.hermes.radio\nPin-Priority: -1\n' > /etc/apt/preferences.d/hermes \
 && apt-get update && apt-get install -y --no-install-recommends mercury libhamlib-utils pulseaudio pulseaudio-utils socat python3 python3-websockets \
 && dpkg-query -W mercury && rm -rf /var/lib/apt/lists/*
COPY provision/lib/mercury_gateway*.py /opt/dxberry/lib/
COPY tests/integration/mercury-gateway/native.py /test/native.py
ENV PYTHONPATH=/opt/dxberry/lib PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python3","-u","/test/native.py"]
