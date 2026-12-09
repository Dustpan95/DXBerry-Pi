#!/bin/bash
# shellcheck shell=bash
app_js8mail_kind() { echo radio; }
app_js8mail_session() { echo yes; }
app_js8mail_label() { echo 'JS8Mail'; }
app_js8mail_multi() { echo no; }
app_js8mail_audio() { echo pulse; }
app_js8mail_screen() { echo yes; }
app_js8mail_needs_service_restart() { echo no; }
app_js8mail_installed() { dxb_apps_installed js8mail; }
app_js8mail_version() { dxb_apps_version js8mail; }
app_js8mail_unit() { dxb_app_session_unit js8mail "$1"; }
app_js8mail_unwire() { return 0; }
app_js8mail_settings_file() { printf '%s/.config/dxberry-js8mail/%s/radio.json\n' "$DXB_APPS_HOME" "$1"; }
app_js8mail_firstfill() { app_js8mail_wire "$1"; }
app_js8mail_wire_each_start() { echo yes; }
app_js8mail_wire() { dxb_community_wire js8mail "$1"; }
app_js8mail_command() { printf '%s\n' python3 "$DXB_LIB/community_desk.py" js8mail "$(app_js8mail_settings_file "$1")"; }
app_js8mail_remote_latest() { dxb_community_source 'snetting/JS8Mail' '91c417c21bf3d69b08125d15e6f4d488174130ba'; }
app_js8mail_install_extra() {
  dxb_apps_installed js8call || dxb_apps_fetch_install js8call "$(dxb_apps_row js8call | jq -r .source)" || return 6
}
