#!/bin/bash
set -euo pipefail
up=$(realpath "${1:?hfmodem checkout}")
sd=$(realpath "${2:?sounddevice checkout}")
pat=$(realpath "${3:?patched Pat binary}")
out=$(realpath -m "${4:?output}")
[[ $(git -C "$up" rev-parse HEAD) == f6b6cf4e07eac6f5d33b631b94b048847bac3658 ]]
[[ $(git -C "$sd" rev-parse HEAD) == c4cc5eb25e1af55a6206d6f877fa422c63853e36 ]]
[[ $(dpkg --print-architecture) == arm64 ]]
pkg=$(mktemp -d); trap 'rm -rf "$pkg"' EXIT
dest=$pkg/usr/lib/dxberry-hfmodem
doc=$pkg/usr/share/doc/hfmodem
mkdir -p "$dest" "$doc" "$pkg/DEBIAN" "$out"
# Preserve upstream's installed module assets and operator tools. No global Python packages are replaced.
python3 -m pip install --no-deps --no-build-isolation --no-compile --target "$dest" \
  "$up/packages/creance" "$up/packages/hfhost" "$up/packages/hfmodem"
(cd "$sd"; python3 sounddevice_build.py)
cp "$sd/sounddevice.py" "$sd/_sounddevice.py" "$dest/"
cp "$sd/LICENSE" "$doc/sounddevice-copyright"
cp -R "$up/LICENSES" "$doc/"
install -m 0755 "$pat" "$dest/pat"
git -C "$up" archive --format=tar.gz --prefix=hfmodem/ HEAD -- packages contrib publish tools LICENSE LICENSES \
  ':!packages/hfmodem/hfmodem/tests' > "$doc/hfmodem-source.tar.gz"
cat > "$doc/source" <<'SRC'
https://github.com/sstjohn/hfmodem/tree/f6b6cf4e07eac6f5d33b631b94b048847bac3658
https://github.com/la5nta/pat/tree/v1.0.1
Pat is privately built with the corresponding contrib/pat patches in the accompanying source archive.
https://github.com/spatialaudio/python-sounddevice/tree/c4cc5eb25e1af55a6206d6f877fa422c63853e36
SRC
cat > "$pkg/DEBIAN/control" <<'CTRL'
Package: hfmodem
Version: 0.7.1+dxb1
Architecture: arm64
Maintainer: DXBerry-Pi maintainers <noreply@github.com>
Depends: python3 (>= 3.13), python3-numpy, python3-scipy, python3-serial, python3-cffi, python3-tk, libportaudio2, libasound2-plugins, libax25, libhamlib-utils, procps
Description: Native experimental HF modems and isolated Pat host for DXBerry
 Provides the Shrike, Brubru, Kestrel and Besra engines.
CTRL
dpkg-deb --root-owner-group --build "$pkg" "$out/hfmodem_0.7.1+dxb1_arm64.deb"
