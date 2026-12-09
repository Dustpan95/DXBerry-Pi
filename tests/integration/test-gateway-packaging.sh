#!/bin/bash
# Compare the final flash image and updater, including the compiled web console.
set -euo pipefail
out=${1:?output directory}
version=${2:?version}
out=$(realpath "$out")
work=$(mktemp -d)
loop=''
cleanup() {
  if mountpoint -q "$work/root"; then umount "$work/root"; fi
  if [[ -n $loop ]]; then losetup -d "$loop"; fi
  rm -rf -- "$work"
}
trap cleanup EXIT
(cd "$out" && sha256sum -c -- ./*.sha256)
xz -dc "$out/DXBerry-Pi-$version-rpi234-arm64.img.xz" > "$work/image"
mkdir "$work/root"
loop=$(losetup --find --show --read-only --partscan "$work/image")
udevadm settle
mount -t ext4 -o ro,noload "${loop}p2" "$work/root"
tar -xzf "$out/dxberry-pi-$version.tar.gz" -C "$work"
# The tarball alone contains RELEASE metadata. The image stamps its release file in /etc.
diff -qr --exclude=RELEASE "$work/root/opt/dxberry" "$work/dxberry"
for file in share/mercury-broadcast.so share/mercury-broadcast-source.tar.gz share/xara.zip \
    bin/dxberry-gateway bin/dxberry-planner lib/receiver_recordings.py lib/winlink_transport.py \
    lib/apps/{freedata,hfmodem,linbpq,hrrm,js8mail,ardopmesh,satdump,openwebrx}.sh; do
  test -s "$work/dxberry/$file"
done
[[ $(cat "$work/dxberry/VERSION") == "$version" && -x $work/root/opt/dxberry/bin/dxberry-gateway ]]
[[ ! -e $work/root/var/lib/dxberry-apps/.local/share/dxberry-gateway ]]
if find "$work/root/etc/systemd/system" -path '*.wants/*mercurygw*' -print -quit | grep -q .; then
  echo 'Fresh image unexpectedly enables a gateway assignment' >&2; exit 1
fi
echo "Flash image and updater contain the same station programs, packaged modems and web console."
