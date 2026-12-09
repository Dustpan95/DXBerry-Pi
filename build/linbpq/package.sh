#!/bin/bash
set -euo pipefail
src=$(realpath "${1:?upstream checkout}")
out=$(realpath -m "${2:?output}")
[[ $(git -C "$src" rev-parse HEAD) == 228047d76f410e13a564fb00787516f69b96ff44 ]]
[[ $(dpkg --print-architecture) == arm64 ]]
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
pkg=$work/pkg
mkdir -p "$work/source" "$pkg/usr/lib/dxberry-linbpq" "$pkg/usr/share/doc/linbpq" "$pkg/DEBIAN" "$out"
git -C "$src" archive --format=tar.gz HEAD > "$pkg/usr/share/doc/linbpq/linbpq-source.tar.gz"
tar xzf "$pkg/usr/share/doc/linbpq/linbpq-source.tar.gz" -C "$work/source"
# The KISS/TCP station uses no packet sockets, privileged ports or device capabilities.
sed -i '/sudo setcap/d' "$work/source/makefile"
make -C "$work/source" -j4 nomqtt LIBS='-lminiupnpc -lm -lz -lpthread -lconfig -lpcap -lbacktrace'
install -m 0755 "$work/source/linbpq" "$pkg/usr/lib/dxberry-linbpq/linbpq"
strip "$pkg/usr/lib/dxberry-linbpq/linbpq"
cp /usr/share/common-licenses/GPL-3 "$pkg/usr/share/doc/linbpq/copyright"
printf '%s\n' 'Upstream commit 228047d76f410e13a564fb00787516f69b96ff44, built with the nomqtt target without setcap.' > "$pkg/usr/share/doc/linbpq/build"
cat > "$pkg/DEBIAN/control" <<'CTRL'
Package: linbpq
Version: 6.0.26+dxb1
Architecture: arm64
Maintainer: DXBerry-Pi maintainers <noreply@github.com>
Depends: libc6, libconfig11, libpcap0.8t64, libminiupnpc18 | libminiupnpc17, zlib1g
Description: LinBPQ NET/ROM packet node and bulletin board for DXBerry
 Upstream source is included with the native Raspberry Pi executable.
CTRL
dpkg-deb --root-owner-group --build "$pkg" "$out/linbpq_6.0.26+dxb1_arm64.deb"
