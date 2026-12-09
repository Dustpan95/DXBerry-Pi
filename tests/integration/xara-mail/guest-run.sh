#!/bin/bash
# Run as root on the ephemeral ARM64 Actions runner. Only the test disk is visible to QEMU.
set -euo pipefail
folder=$(mktemp -d)
container=$(docker create dxberry-xara-guest)
trap 'docker rm "$container" >/dev/null; rm -rf "$folder"' EXIT
mkdir "$folder/root"
docker export "$container" | tar -x -C "$folder/root"
kernels=("$folder"/root/boot/vmlinuz-*)
[[ ${#kernels[@]} == 1 && -f ${kernels[0]} ]]
kernel=${kernels[0]}
version=${kernel##*/vmlinuz-}
initrd=$folder/root/boot/initrd.img-$version
test -s "$initrd"
if file "$kernel" | grep -qi 'gzip compressed'; then gzip -dc "$kernel" > "$folder/Image"; kernel=$folder/Image; fi
truncate -s 2400M "$folder/station.img"
mkfs.ext4 -q -F -d "$folder/root" "$folder/station.img"
acceleration=(-accel "tcg,thread=multi" -cpu max)
if [[ -c /dev/kvm ]]; then acceleration=(-accel kvm -cpu host); fi
timeout --kill-after=10 420 qemu-system-aarch64 -machine virt "${acceleration[@]}" -smp 3 -m 1536 \
  -nodefaults -no-reboot -display none -serial stdio -monitor none -nic none \
  -kernel "$kernel" -initrd "$initrd" -append 'root=/dev/vda rw rootwait console=ttyAMA0 init=/bench-init panic=-1' \
  -drive "if=none,file=$folder/station.img,format=raw,id=os" -device virtio-blk-device,drive=os | tee "$folder/console"
grep -q '^DXB_XARA_MAIL_PASS' "$folder/console"
