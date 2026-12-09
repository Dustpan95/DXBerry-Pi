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
for file in VERSION bin/dxberryd bin/dxberry-gateway lib/mercury_gateway{,_host,_bridge,_discovery,_detector,_spectrum,_chat,_mail,_files}.py \
    bin/dxberry-freedv bin/dxberry-freedv-session lib/apps/freedv.sh bin/dxberry-mail bin/dxberry-fldigi lib/{winlink_mail,winlink_files,fldigi_desk,fldigi_images}.py lib/apps/{mercury,mercurygw,fldigi,pat}.sh templates/dxberry-mercury-gateway@.service share/apps.tsv; do
  cmp "$work/root/opt/dxberry/$file" "$work/dxberry/$file"
done
for file in share/mercury-broadcast.so share/mercury-broadcast-source.tar.gz bin/dxberry-relay lib/hfrelay.py lib/apps/hfrelay.sh templates/dxberry-hfrelay@.service; do
  cmp "$work/root/opt/dxberry/$file" "$work/dxberry/$file"
done
[[ $(cat "$work/dxberry/VERSION") == "$version" && -x $work/root/opt/dxberry/bin/dxberry-gateway ]]
[[ ! -e $work/root/var/lib/dxberry-apps/.local/share/dxberry-gateway ]]
if find "$work/root/etc/systemd/system" -path '*.wants/*mercurygw*' -print -quit | grep -q .; then
  echo 'Fresh image unexpectedly enables a gateway assignment' >&2; exit 1
fi
echo "Flash image and updater contain the same gateway, Winlink mailbox, digital operating desk and station console."
