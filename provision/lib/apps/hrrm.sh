#!/bin/bash
# shellcheck shell=bash
app_hrrm_kind() { echo radio; }
app_hrrm_session() { echo yes; }
app_hrrm_label() { echo 'Ham Radio Relay Messenger'; }
app_hrrm_multi() { echo no; }
app_hrrm_audio() { echo pulse; }
app_hrrm_screen() { echo yes; }
app_hrrm_needs_service_restart() { echo no; }
app_hrrm_installed() { dxb_apps_installed hrrm; }
app_hrrm_version() { dxb_apps_version hrrm; }
app_hrrm_unit() { dxb_app_session_unit hrrm "$1"; }
app_hrrm_unwire() { return 0; }
app_hrrm_settings_file() { printf '%s/.config/dxberry-hrrm/%s/radio.json\n' "$DXB_APPS_HOME" "$1"; }
app_hrrm_firstfill() { app_hrrm_wire "$1"; }
app_hrrm_wire_each_start() { echo yes; }
app_hrrm_wire() { dxb_community_wire hrrm "$1"; }
app_hrrm_command() { printf '%s\n' python3 "$DXB_LIB/community_desk.py" hrrm "$(app_hrrm_settings_file "$1")"; }
app_hrrm_remote_latest() { dxb_community_source 'gh42lb/HRRM' '644a827480ff41641272e2157a2138b4a7bc20c3'; }
app_hrrm_install_extra() {
  local root="$DXB_APPS_OPT/hrrm"
  rm -f "$root/hrrm.key" "$root/hrrm.crt"
  install -d -m 0755 -o "$DXB_APPS_USER" "$root/runtime" || return 6
  "$DXB_RUNUSER" -u "$DXB_APPS_USER" -- python3 -m venv --system-site-packages "$root/runtime" || return 6
  "$DXB_RUNUSER" -u "$DXB_APPS_USER" -- "$root/runtime/bin/pip" install --no-deps --disable-pip-version-check -r "$DXB_SHARE/hrrm-requirements.txt"
}
