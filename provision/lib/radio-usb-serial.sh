#!/bin/bash
# A udev PROGRAM match for serial-less devices and serials containing udev
# pattern characters. Compare against the nearest USB device, never its hub.
set -eu
[[ $# == 2 && $1 == /devices/* && $2 == s* ]] || exit 1
node=${DXB_SYSFS_ROOT:-/sys}$1
while [[ -d $node && $node != / ]]; do
  if [[ -f $node/idVendor && -f $node/idProduct ]]; then
    serial=''
    if [[ -f $node/serial ]]; then read -r serial < "$node/serial"; fi
    [[ s$(printf '%s' "$serial" | base64 -w0) == "$2" ]]
    exit
  fi
  node=${node%/*}
done
exit 1
