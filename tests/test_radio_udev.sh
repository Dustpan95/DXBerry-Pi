#!/usr/bin/env bash
# Each test starts its own registry fixture.
# shellcheck disable=SC2030,SC2031
# shellcheck disable=SC1091,SC2034,SC2317
source "$DXB_LIB/common.sh"
source "$DXB_LIB/config.sh"
source "$DXB_LIB/radio.sh"
source "$DXB_LIB/radio_udev.sh"
source "$DXB_ROOT/tests/fixtures/sysfs.sh"

udev_env() {
  export DXB_STATE_DIR=$TEST_TMP/state DXB_LOG_FILE=$TEST_TMP/state/log DXB_RUN_DIR=$TEST_TMP/run DXB_SYSFS_ROOT=$TEST_TMP/sys \
    DXB_RADIO_PROFILES=$DXB_ROOT/provision/share/radio-profiles.tsv DXB_RADIOS_FILE=$TEST_TMP/state/radios.json \
    DXB_UDEV_RULES_FILE=$TEST_TMP/etc/70.rules DXB_MODPROBE_FILE=$TEST_TMP/etc/dxberry-audio.conf DXB_UDEVADM=fake_udevadm
  mkdir -p "$DXB_STATE_DIR" "$TEST_TMP/etc"; : > "$TEST_TMP/calls"
  fake_udevadm() { echo "udevadm $*" >> "$TEST_TMP/calls"; }
  DXB_STATUS_LINES=(); DXB_FAILED_STEPS=()
}
digirig_record() {
  fx_scene "$DXB_SYSFS_ROOT" digirig; dxb_radio_scan_cache; dxb_radio_load
  dxb_radio_add radio1 '{"audio":"1","cat":"2","label":"TM-V71"}' > /dev/null
}

test_udev_rules_match_expected_file() {
  udev_env; digirig_record
  dxb_radio_udev_rules "$DXB_RADIOS" > "$TEST_TMP/out.rules"
  cmp -s "$TEST_TMP/out.rules" "$DXB_ROOT/tests/fixtures/udev/digirig.rules" || { _fail "rules differ"; diff "$DXB_ROOT/tests/fixtures/udev/digirig.rules" "$TEST_TMP/out.rules" >&2; }
}

test_udev_rules_empty_record_has_head_and_trailer_only() {
  udev_env; dxb_radio_load
  local out; out=$(dxb_radio_udev_rules "$DXB_RADIOS")
  assert_contains "$out" 'IMPORT{builtin}="path_id"'
  assert_contains "$out" 'TAG=="dxberry-radio", ACTION=="add|remove"'
  # the fallback: a remove event whose db-restored tags cannot be relied on still runs the apply
  assert_contains "$out" 'ACTION=="remove", SUBSYSTEM=="sound|tty|hidraw", RUN+="/bin/systemctl --no-block start dxberry-radio-hotplug.service"'
  assert_not_contains "$out" 'SYMLINK'
}

test_udev_rules_ptt_serial_and_no_audio() {
  udev_env; fx_scene "$DXB_SYSFS_ROOT" two-digirigs; dxb_radio_scan_cache; dxb_radio_load
  dxb_radio_add cat1 '{"cat":"2","ptt_serial":"4","ptt_type":"RTS"}' > /dev/null
  local out; out=$(dxb_radio_udev_rules "$DXB_RADIOS")
  assert_contains "$out" 'SYMLINK+="dxberry/cat1-cat"'
  assert_contains "$(grep -F 'SYMLINK+="dxberry/cat1-ptt"' <<< "$out")" 'ENV{ID_PATH}=="*-usb-0:1.4:1.0"'
  assert_not_contains "$out" 'ATTR{id}'
}

test_udev_rules_label_newline_is_neutralized() {
  udev_env; digirig_record
  DXB_RADIOS=$(jq -c '.radios.radio1.label = "bad\nlabel"' <<< "$DXB_RADIOS")
  local out line
  out=$(dxb_radio_udev_rules "$DXB_RADIOS")
  # 3 head IMPORT{builtin} lines + 3 per-radio rule lines (audio, cat, hid) for the digirig record
  assert_eq "$(grep -c '^SUBSYSTEM' <<< "$out")" "6"
  while IFS= read -r line; do
    [[ -z $line || $line == \#* ]] && continue
    case $line in
      SUBSYSTEM==*|TAG==*|ACTION==*) ;;
      *) _fail "unexpected rule line shape: $line" ;;
    esac
  done <<< "$out"
}

test_udev_write_missing_template_fails_cleanly() {
  udev_env; digirig_record
  mkdir -p "$TEST_TMP/empty-templates"
  # the override is scoped to this one call: bash restores DXB_TEMPLATES when it returns, so a
  # failing assertion below can never leak an empty template directory into the next test
  DXB_TEMPLATES=$TEST_TMP/empty-templates dxb_radio_udev_write "$DXB_RADIOS"; assert_eq "$?" "6"
  assert_eq "$(cat "$TEST_TMP/calls")" ""
  [[ ! -f $DXB_UDEV_RULES_FILE ]] || _fail "rules file was written despite a missing template"
}

test_udev_write_reloads_only_on_change() {
  udev_env; digirig_record
  assert_ok dxb_radio_udev_write "$DXB_RADIOS"
  assert_contains "$(cat "$TEST_TMP/calls")" "udevadm control --reload"
  assert_contains "$(cat "$TEST_TMP/calls")" "udevadm trigger --action=add --subsystem-match=sound --subsystem-match=tty --subsystem-match=hidraw"
  : > "$TEST_TMP/calls"
  dxb_radio_udev_write "$DXB_RADIOS"; assert_eq "$?" "1"
  assert_eq "$(cat "$TEST_TMP/calls")" ""
}

test_modprobe_install_idempotent() {
  udev_env
  assert_ok dxb_radio_modprobe_install
  assert_file_contains "$DXB_MODPROBE_FILE" "options snd slots=snd_usb_audio"
  dxb_radio_modprobe_install; assert_eq "$?" "1"
}

test_aprs_buffer_is_scoped_to_each_opted_in_radio() (
  local DXB_RADIOS
  udev_env
  DXB_APRS_PCM_FILE=$TEST_TMP/alsa/91-dxberry-aprs.conf
  DXB_RADIOS='{"radios":{"base":{"audio":{},"rigctld_port":4532,"aprs_capture":"buffered"},"field":{"audio":{},"rigctld_port":4540,"aprs_capture":"buffered"},"other":{"audio":{}}}}'
  assert_ok dxb_radio_aprs_pcm_config
  assert_file_contains "$DXB_APRS_PCM_FILE" "hw:CARD=BASE,DEV=0"
  assert_file_contains "$DXB_APRS_PCM_FILE" "pcm.dxberry_aprs_field"
  assert_file_contains "$DXB_APRS_PCM_FILE" "ipc_key 42804540"
  assert_file_not_contains "$DXB_APRS_PCM_FILE" "OTHER"
  DXB_RADIOS='{"radios":{}}'
  assert_ok dxb_radio_aprs_pcm_config
  [[ ! -e $DXB_APRS_PCM_FILE ]] || _fail "removed radio left a capture device"
)

test_swapped_usb_radios_keep_distinct_rules_and_discovery() (
  local DXB_RADIOS
  udev_env; digirig_record
  DXB_RADIOS=$(jq '.radios.field = (.radios.radio1 | .cat.serial = "field-unit" | .audio.vidpid = "0c26:0036" | .hid = null)' <<< "$DXB_RADIOS")
  local rules
  rules=$(dxb_radio_udev_rules "$DXB_RADIOS")
  assert_contains "$rules" 'ATTRS{serial}=="field-unit", SYMLINK+="dxberry/field-cat"'
  assert_contains "$rules" 'ATTRS{serial}=="0001", SYMLINK+="dxberry/radio1-cat"'
  # Replacing a saved interface at the same port must offer registration again.
  DXB_RADIO_SCAN=$(jq 'map(.functions |= map(if .kind == "serial" then .serial = "new-unit" else . end))' <<< "$DXB_RADIO_SCAN")
  assert_eq "$(dxb_radio_unpinned | jq -r '.[].functions[].serial')" new-unit
  DXB_RADIOS=$(jq 'del(.radios.field) | del(.radios.radio1.cat.serial,.radios.radio1.cat.vidpid)' <<< "$DXB_RADIOS")
  assert_eq "$(dxb_radio_unpinned)" '[]'
)

test_udev_serial_match_uses_nearest_device_and_literal_serial() (
  udev_env
  local dir=/devices/hub/adapter helper=$DXB_LIB/radio-usb-serial.sh
  mkdir -p "$DXB_SYSFS_ROOT$dir/tty/ttyUSB1"
  touch "$DXB_SYSFS_ROOT/devices/hub/idVendor" "$DXB_SYSFS_ROOT/devices/hub/idProduct" "$DXB_SYSFS_ROOT$dir/idVendor" "$DXB_SYSFS_ROOT$dir/idProduct"
  echo parent > "$DXB_SYSFS_ROOT/devices/hub/serial"
  assert_ok bash "$helper" "$dir/tty/ttyUSB1" s
  printf '%s\n' 'unit[7]*|a b' > "$DXB_SYSFS_ROOT$dir/serial"
  assert_ok bash "$helper" "$dir/tty/ttyUSB1" "s$(printf %s 'unit[7]*|a b' | base64 -w0)"
  assert_fails bash "$helper" "$dir/tty/ttyUSB1" s
)
