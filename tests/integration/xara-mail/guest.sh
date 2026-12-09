#!/bin/bash
# PID 1 in an offline, disposable Debian ARM64 guest.
set -eu
finish() {
  rc=$?
  if (( rc == 0 )); then echo DXB_XARA_MAIL_PASS; else echo "XARA mail guest failed ($rc)"; fi
  sync
  echo o >/proc/sysrq-trigger
  exec sleep infinity
}
trap finish EXIT
mountpoint -q /proc || mount -t proc proc /proc
mountpoint -q /sys || mount -t sysfs sys /sys
mountpoint -q /dev || mount -t devtmpfs devtmpfs /dev
ip link set lo up
modprobe snd-aloop id=DXBTEST pcm_substreams=1
cat /proc/asound/cards
test -c /dev/snd/pcmC0D0p && test -c /dev/snd/pcmC0D1c
chgrp audio /dev/snd/*
chmod g+rw /dev/snd/*
cd /source
runuser -u bench -- env PYTHONPATH=/source/provision/lib PYTHONDONTWRITEBYTECODE=1 python3 -u tests/integration/packet-mail/native.py xara
