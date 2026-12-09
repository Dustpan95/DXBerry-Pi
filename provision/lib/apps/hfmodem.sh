#!/bin/bash
app_hfmodem_kind() { echo radio; }
app_hfmodem_session() { echo yes; }
app_hfmodem_label() { echo 'Experimental HF modem desk'; }
app_hfmodem_multi() { echo no; }
app_hfmodem_audio() { echo pulse; }
app_hfmodem_screen() { echo yes; }
app_hfmodem_needs_service_restart() { echo no; }
app_hfmodem_installed() { dxb_apps_installed hfmodem; }
app_hfmodem_version() { dxb_apps_version hfmodem; }
app_hfmodem_unit() { dxb_app_session_unit hfmodem "$1"; }
app_hfmodem_unwire() { return 0; }
app_hfmodem_settings_file() { printf '%s/.config/dxberry-hfmodem/%s/radio.json\n' "$DXB_APPS_HOME" "$1"; }
app_hfmodem_firstfill() { app_hfmodem_wire "$1"; }
app_hfmodem_wire_each_start() { echo yes; }
app_hfmodem_wire() {
  local st wire f
  st=$(dxb_apps_station) || return 6
  wire=$(dxb_apps_wiring "$1") || return 6
  f=$(app_hfmodem_settings_file "$1")
  mkdir -p "${f%/*}" || return 6
  jq -cn --argjson station "$st" --argjson wire "$wire" '{call:$station.call,grid:$station.grid,radio:$wire.radio,label:$wire.label,ptt:$wire.ptt,rigctld:$wire.rigctld}' > "$f"
}
app_hfmodem_command() { printf '%s\n' python3 "$DXB_LIB/hfmodem_desk.py" "$(app_hfmodem_settings_file "$1")"; }
app_hfmodem_remote_latest() { dxb_station_package_latest hfmodem; }
