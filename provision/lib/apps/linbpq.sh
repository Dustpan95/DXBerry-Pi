#!/bin/bash
app_linbpq_kind() { echo radio; }
app_linbpq_session() { echo yes; }
app_linbpq_label() { echo 'LinBPQ packet node'; }
app_linbpq_multi() { echo no; }
app_linbpq_audio() { echo alsa; }
app_linbpq_screen() { echo yes; }
app_linbpq_needs_service_restart() { echo no; }
app_linbpq_installed() { dxb_apps_installed linbpq; }
app_linbpq_version() { dxb_apps_version linbpq; }
app_linbpq_unit() { dxb_app_session_unit linbpq "$1"; }
app_linbpq_unwire() { return 0; }
app_linbpq_settings_file() { printf '%s/.local/share/dxberry-linbpq/%s/radio.json\n' "$DXB_APPS_HOME" "$1"; }
app_linbpq_firstfill() { app_linbpq_wire "$1"; }
app_linbpq_wire_each_start() { echo yes; }
app_linbpq_wire() {
  local st w f
  st=$(dxb_apps_station) || return 6
  w=$(dxb_apps_wiring "$1") || return 6
  f=$(app_linbpq_settings_file "$1")
  mkdir -p "${f%/*}" || return 6
  jq -cn --argjson st "$st" --argjson w "$w" '$w + {call:$st.call,grid:$st.grid}' > "$f"
}
app_linbpq_command() { printf '%s\n' python3 "$DXB_LIB/linbpq_desk.py" "$(app_linbpq_settings_file "$1")"; }
app_linbpq_remote_latest() { dxb_station_package_latest linbpq; }
