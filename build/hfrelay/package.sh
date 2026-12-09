#!/usr/bin/env bash
# Package a verified, pinned upstream hm-net checkout for a Debian arm64 station.
set -euo pipefail
src=$(realpath "${1:?upstream source}")
out=$(realpath -m "${2:?output directory}")
[[ $(dpkg --print-architecture) == arm64 ]]
commit=$(git -C "$src" rev-parse HEAD)
expected=$(cat "$(dirname "$0")/upstream")
[[ $commit == "$expected" ]] || { echo "Unexpected hm-net source revision." >&2; exit 1; }
(cd "$src"; cargo build --release --locked --bin hm)
work=$(mktemp -d)
trap 'rm -r "$work"' EXIT
mkdir -p "$out" "$work/DEBIAN" "$work/usr/share/doc/hfrelay"
install -D -m755 "$src/target/release/hm" "$work/usr/lib/dxberry-hfrelay/hm"
strip --strip-unneeded "$work/usr/lib/dxberry-hfrelay/hm"
install -m644 "$src"/LICENSE* "$work/usr/share/doc/hfrelay/"
version=$(python3 -c 'import sys,tomllib; print(tomllib.load(open(sys.argv[1],"rb"))["workspace"]["package"]["version"])' "$src/Cargo.toml")
version="${version}+dxb1"
printf '%s\n' "$commit" > "$work/usr/share/doc/hfrelay/upstream-commit"
cat > "$work/DEBIAN/control" <<EOF
Package: hfrelay
Version: $version
Architecture: arm64
Maintainer: DXBerry-Pi maintainers <noreply@github.com>
Depends: libc6, libgcc-s1, libasound2t64, libsqlite3-0
Homepage: https://github.com/mashu/hm
Description: Native hm-net station for experimental HF packet relay messaging
 Exchanges signed cleartext messages, tracks custody, and serves a station web API.
EOF
dpkg-deb --root-owner-group --build "$work" "$out/hfrelay_${version}_arm64.deb"
