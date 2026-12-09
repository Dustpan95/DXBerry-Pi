#!/bin/bash
# shellcheck shell=bash
app_freedata_kind() { echo radio; }
app_freedata_session() { echo yes; }
app_freedata_label() { echo FreeDATA; }
app_freedata_multi() { echo no; }
app_freedata_audio() { echo pulse; }
app_freedata_screen() { echo yes; }
app_freedata_needs_service_restart() { echo no; }
app_freedata_installed() { dxb_apps_installed freedata; }
app_freedata_version() { dxb_apps_version freedata; }
app_freedata_unit() { dxb_app_session_unit freedata "$1"; }
app_freedata_unwire() { return 0; }
app_freedata_settings_file() { printf '%s/.config/dxberry-freedata/%s/config.ini\n' "$DXB_APPS_HOME" "$1"; }
app_freedata_firstfill() { app_freedata_wire "$1"; }
app_freedata_wire_each_start() { echo yes; }
app_freedata_wire() {
  local st w f
  st=$(dxb_apps_station) || return 6
  w=$(dxb_apps_wiring "$1") || return 6
  f=$(app_freedata_settings_file "$1")
  python3 "$DXB_LIB/freedata_station.py" configure "$f" "$(jq -r .call <<< "$st")" "$(jq -r .grid <<< "$st")" "$(jq -r .rigctld <<< "$w")" "$(jq -r .ptt <<< "$w")"
}
app_freedata_command() { printf '%s\n' python3 "$DXB_LIB/freedata_station.py" run "$(app_freedata_settings_file "$1")"; }
app_freedata_remote_latest() { dxb_station_package_latest freedata; }
