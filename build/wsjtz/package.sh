#!/bin/bash
# Build the native decoder and GUI together under a private prefix.
set -euo pipefail
version=2.0.21
revision=4
sum=4c48403ff0d3981f14a3182c2c3ce16d37c43338a18aa26b3ea16ce657053b2c
[[ $(dpkg --print-architecture) == arm64 ]]
mkdir -p src out /out
archive="wsjtz-${version}-source.tar.gz"
curl --fail --location --retry 3 --proto '=https' --proto-redir '=https' \
    "https://codeload.github.com/sq9fve/wsjt-z/tar.gz/refs/tags/v$version" -o "/out/$archive"
printf '%s  %s\n' "$sum" "/out/$archive" | sha256sum --check -
tar -xzf "/out/$archive" -C src --strip-components=1
# Upstream ships mixed line endings. Normalize the patched translation unit.
sed -i 's/\r$//' src/main.cpp src/widgets/mainwindow.{cpp,h}
patch -d src -p1 < /recipe/startup-mode.patch
patch -d src -p1 < /recipe/operating-profile.patch
# The fork still uses the upstream Qt identity for its INI, lock, decoder
# shared memory, and log directory. Give it an independent identity at source.
sed -i 's/a.setApplicationName ("WSJT-X")/a.setApplicationName ("WSJT-Z")/' src/main.cpp
grep -Fq 'a.setApplicationName ("WSJT-Z")' src/main.cpp
sed -i 's/ -Werror -Wall/ -Wall/; s/ -mtune=native / /g' src/CMakeLists.txt
cmake -G Ninja -S src -B out -DCMAKE_INSTALL_PREFIX=/opt/wsjtz \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE='-O2 -DNDEBUG' \
    -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
    -DCMAKE_Fortran_FLAGS=-fallow-argument-mismatch -DWSJT_SKIP_MANPAGES=ON \
    -DWSJT_GENERATE_DOCS=OFF -DWSJT_BUILD_UTILS=ON
cmake --build out --parallel 4 --target wsjtx jt9 wsprd fmtave fcal fmeasure ft8sim -- -k 12
pkgversion="$version+dxb$revision"
prefix=pkg/opt/wsjtz
mkdir -p "$prefix/bin" "$prefix/share/wsjtx" pkg/usr/bin pkg/DEBIAN pkg/usr/share/doc/wsjtz debian
for exe in wsjtx jt9 wsprd fmtave fcal fmeasure; do install -s "out/$exe" "$prefix/bin/"; done
install -m644 src/ALLCALL7.TXT "$prefix/bin/"
install -m644 src/{cty.dat,cty.dat_copyright.txt,USState.db,eclipse.txt,contrib/Ephemeris/JPLEPH} "$prefix/share/wsjtx/"
ln -s /opt/wsjtz/bin/wsjtx pkg/usr/bin/wsjtz
install -m644 src/{AUTHORS,COPYING} /recipe/{startup-mode,operating-profile}.patch pkg/usr/share/doc/wsjtz/
printf '%s\n' auto-call auto-cq > "$prefix/share/wsjtx/startup-modes"
install -Dm644 /recipe/radio-levels.py "$prefix/lib/radio-levels.py"
touch "$prefix/share/wsjtx/operating-profile" "$prefix/share/wsjtx/db-levels"
printf 'Source: wsjtz\nMaintainer: DXBerry-Pi project\n\nPackage: wsjtz\nArchitecture: arm64\nDescription: WSJT-Z for DXBerry-Pi\n' > debian/control
deps=$(dpkg-shlibdeps -O "$prefix"/bin/{wsjtx,jt9,wsprd,fmtave,fcal,fmeasure})
cat > pkg/DEBIAN/control <<CONTROL
Package: wsjtz
Version: $pkgversion
Architecture: arm64
Section: hamradio
Priority: optional
Maintainer: DXBerry-Pi project <noreply@github.com>
Depends: ${deps#shlibs:Depends=}, python3, libqt5sql5-sqlite, libqt5multimedia5-plugins
Homepage: https://github.com/sq9fve/wsjt-z
Description: WSJT-Z weak-signal radio program and native decoder
 Installs alongside WSJT-X with independent per-radio settings and logs.
CONTROL
deb="/out/wsjtz_${pkgversion}_arm64.deb"
dpkg-deb --root-owner-group --build pkg "$deb"
dpkg -i "$deb"
# Exercise both the decoder and the GUI without any physical radio.
mkdir wav
(cd wav && ../out/ft8sim 'CQ K1ABC FN42' 1500 0 0 0 1 10 && /opt/wsjtz/bin/jt9 -8 ./*.wav | grep -F 'CQ K1ABC FN42')
# Container-local Hamlib dummy. No serial, sound or radio device is attached.
rigctld -m 1 -P RIG -T 127.0.0.1 -t 24532 >/dev/null 2>&1 &
fixture_rig=$!
trap 'kill "$fixture_rig" 2>/dev/null || true' EXIT
useradd --create-home fixture
for mode in manual auto-call auto-cq; do
    timeout 100 runuser -u fixture -- xvfb-run -a bash /recipe/smoke.sh "$mode"
done
(cd /out && sha256sum "$(basename "$deb")" > "$(basename "$deb").sha256")
