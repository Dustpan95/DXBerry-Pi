FROM debian:trixie-slim
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    build-essential gfortran cmake ninja-build pkg-config ccache ca-certificates curl \
    libboost-log-dev libfftw3-dev libhamlib-dev libhamlib-utils libusb-1.0-0-dev libudev-dev \
    qtbase5-dev qttools5-dev qttools5-dev-tools qttranslations5-l10n libqt5serialport5-dev \
    qtmultimedia5-dev libqt5websockets5-dev libqt5sql5-sqlite libqt5multimedia5-plugins \
    imagemagick tesseract-ocr x11-utils xvfb xauth openbox wmctrl pulseaudio pulseaudio-utils \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY build/wsjtz/ /recipe/
ENTRYPOINT ["/bin/bash", "/recipe/package.sh"]
