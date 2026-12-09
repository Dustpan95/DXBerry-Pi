#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2034,SC2317
source "$DXB_LIB/common.sh"
source "$DXB_LIB/config.sh"
source "$DXB_LIB/gps.sh"
source "$DXB_LIB/radio.sh"
source "$DXB_LIB/update.sh"
source "$DXB_LIB/inifile.sh"
source "$DXB_LIB/apps.sh"
source "$DXB_LIB/apps/freedv.sh"
source "$DXB_ROOT/tests/fixtures/apps.sh"

test_freedv_profile_is_independent_and_preserves_native_settings() {
  fx_apps_env
  local f
  f=$(app_freedv_settings_file radio2)
  mkdir -p "${f%/*}"
  printf '[Audio]\nSquelchLevel=9\n' > "$f"
  app_freedv_firstfill radio2
  app_freedv_wire radio2
  assert_eq "$(dxb_ini_get "$f" Audio SquelchLevel)" 9
  assert_eq "$(dxb_ini_get "$f" Hamlib SerialPort)" 127.0.0.1:4534
  assert_eq "$(dxb_ini_get "$f" Hamlib RigNameStr)" 'Hamlib NET rigctl'
  assert_eq "$(dxb_ini_get "$f" Rig UseSerialPTT)" 0
  [[ ! -f $(app_freedv_settings_file radio1) ]] || fail "Another radio's FreeDV settings were changed"
}

test_freedv_lists_only_unassigned_duplex_headsets_and_requires_saved_device() (
  fx_apps_env
  export DXB_SND_DEV="$TEST_TMP/snd"
  mkdir -p "$DXB_SND_DEV" "$DXB_STATE_DIR/freedv"
  touch "$DXB_SND_DEV"/pcmC{1,2}D0{p,c} "$DXB_SND_DEV/pcmC3D0p"
  DXB_RADIOS='{"radios":{"r":{"audio":{"path":"usb-0:1:1.0","serial":"R","vidpid":"a:b"}}}}'
  dxb_radio_scan() { echo '[{"functions":[{"kind":"audio","kernel":"card1","path":"usb-0:1:1.0","serial":"R","vidpid":"a:b"},{"kind":"audio","kernel":"card2","product":"Headset","path":"usb-0:2:1.0","serial":"H","vidpid":"a:b"},{"kind":"audio","kernel":"card3","path":"usb-0:3:1.0","vidpid":"a:b"}]}]'; }
  dxb_radio_alsa_id() { echo "A${1#card}"; }
  local devices
  devices=$(dxb_freedv_headsets)
  assert_eq "$(jq -r 'length' <<< "$devices")" 1
  assert_eq "$(jq -r '.[0].label' <<< "$devices")" Headset
  jq -r '.[0].key' <<< "$devices" > "$DXB_STATE_DIR/freedv/r"
  assert_eq "$(dxb_freedv_resolve_headset r)" A2
  dxb_radio_scan() { echo '[]'; }
  if dxb_freedv_resolve_headset r > /dev/null 2>&1; then fail 'Missing headset accepted'; fi
)
