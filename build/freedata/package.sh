#!/usr/bin/env bash
set -euo pipefail
up=$(realpath "${1:?upstream checkout}")
out=$(realpath -m "${2:?output directory}")
sd=$(realpath "${3:?python-sounddevice checkout}")
[[ $(git -C "$sd" rev-parse HEAD) == c4cc5eb25e1af55a6206d6f877fa422c63853e36 ]]
codec=$(realpath "${4:?Codec2 checkout}")
[[ $(git -C "$codec" rev-parse HEAD) == 310777b1c6f1af0bc7c72f5b32f80f6fd9136962 ]]
[[ $(dpkg --print-architecture) == arm64 ]]
[[ $(git -C "$up" rev-parse HEAD) == 2b3f037db7aefa5c693acbbf51548fd43cd0e1c3 ]]
(
  cd "$up/freedata_gui"
  # v0.18.2 ships inconsistent uuid versions in its manifest and lock.
  npm install --package-lock-only --ignore-scripts --no-audit --no-fund
  npm ci --no-audit --no-fund
  ./node_modules/.bin/vue-cli-service build
)
pkg=$(mktemp -d)
trap 'rm -rf "$pkg"' EXIT
dest=$pkg/usr/lib/dxberry-freedata
mkdir -p "$dest/freedata_gui" "$pkg/usr/share/doc/freedata" "$pkg/DEBIAN" "$out"
cp -R "$up/freedata_server" "$dest/"
(cd "$sd"; python3 sounddevice_build.py)
cp "$sd/sounddevice.py" "$sd/_sounddevice.py" "$dest/"
cp "$sd/LICENSE" "$pkg/usr/share/doc/freedata/sounddevice-copyright"
rm -r "$dest/freedata_server/lib/codec2"
mkdir "$dest/freedata_server/lib/codec2"
cmake -S "$codec" -B "$pkg/codec-build" -DCMAKE_BUILD_TYPE=Release
cmake --build "$pkg/codec-build" --target codec2 --parallel 4
install -m 0644 "$pkg/codec-build/src/libcodec2.so" "$dest/freedata_server/lib/codec2/libcodec2.so"
rm -rf "$pkg/codec-build"
git -C "$codec" archive --format=tar.gz --prefix=codec2/ HEAD > "$pkg/usr/share/doc/freedata/codec2-source.tar.gz"
cp "$codec/COPYING" "$pkg/usr/share/doc/freedata/codec2-copyright"
cp -R "$up/freedata_gui/dist" "$dest/freedata_gui/"
cp "$up/LICENSE" "$pkg/usr/share/doc/freedata/copyright"
cat > "$pkg/DEBIAN/control" <<'EOF'
Package: freedata
Version: 0.18.2+dxb1
Architecture: arm64
Maintainer: DXBerry-Pi maintainers <noreply@github.com>
Depends: python3, python3-numpy, python3-psutil, python3-serial, python3-cffi, libportaudio2, python3-structlog, python3-requests, python3-chardet, python3-colorama, python3-ordered-set, python3-sqlalchemy, python3-websocket, python3-fastapi, python3-uvicorn, python3-websockets, libasound2-plugins
Description: FreeDATA HF messaging modem and graphical station client
 Built from upstream FreeDATA for native Raspberry Pi operation.
Homepage: https://freedata.app
EOF
dpkg-deb --root-owner-group --build "$pkg" "$out/freedata_0.18.2+dxb1_arm64.deb"
