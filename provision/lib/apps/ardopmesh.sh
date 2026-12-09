#!/bin/bash
# shellcheck shell=bash
app_ardopmesh_kind() { echo radio; }
app_ardopmesh_session() { echo yes; }
app_ardopmesh_label() { echo 'ARDOP Mesh Chat'; }
app_ardopmesh_multi() { echo no; }
app_ardopmesh_audio() { echo alsa; }
app_ardopmesh_screen() { echo yes; }
app_ardopmesh_needs_service_restart() { echo no; }
app_ardopmesh_installed() { dxb_apps_installed ardopmesh; }
app_ardopmesh_version() { dxb_apps_version ardopmesh; }
app_ardopmesh_unit() { dxb_app_session_unit ardopmesh "$1"; }
app_ardopmesh_unwire() { return 0; }
app_ardopmesh_settings_file() { printf '%s/.config/dxberry-ardopmesh/%s/radio.json\n' "$DXB_APPS_HOME" "$1"; }
app_ardopmesh_firstfill() { app_ardopmesh_wire "$1"; }
app_ardopmesh_wire_each_start() { echo yes; }
app_ardopmesh_wire() { dxb_community_wire ardopmesh "$1"; }
app_ardopmesh_command() { printf '%s\n' python3 "$DXB_LIB/community_desk.py" ardopmesh "$(app_ardopmesh_settings_file "$1")"; }
app_ardopmesh_remote_latest() { dxb_community_source 'KD9YQK/ardopmeshchat' '62d853be378633481763ce21725c462a894b0da8'; }
app_ardopmesh_install_extra() {
  python3 "$DXB_LIB/ardop_mesh_compat.py" "$DXB_APPS_OPT/ardopmesh" || return 6
  dxb_apps_fetch_install meshardop 'github:pflarue/ardop:bin=^ardopcf_arm_Linux_64$' ardopcf
}
