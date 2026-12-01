#!/bin/bash
# shellcheck shell=bash
# WSJT-Z has its own Qt identity and decoder installation.
app_wsjtz_kind() { echo radio; }
app_wsjtz_session() { echo yes; }
app_wsjtz_label() { echo WSJT-Z; }
app_wsjtz_multi() { echo yes; }
app_wsjtz_audio() { echo alsa; }
app_wsjtz_screen() { echo yes; }
app_wsjtz_needs_service_restart() { echo no; }
app_wsjtz_installed() { dxb_apps_installed wsjtz; }
app_wsjtz_version() { dxb_apps_version wsjtz; }
app_wsjtz_unit() { dxb_app_session_unit wsjtz "$1"; }
# nothing to undo: the settings file stays for the next time the radio is claimed
app_wsjtz_unwire() { return 0; }
app_wsjtz_settings_file() { printf '%s/.config/WSJT-Z - %s.ini\n' "$DXB_APPS_HOME" "$1"; }

app_wsjtz_firstfill() {
  dxb_app_load wsjtx || return 6
  _dxb_wsjtx_firstfill_file "$(app_wsjtz_settings_file "$1")"
}
app_wsjtz_wire() {
  dxb_app_load wsjtx || return 6
  _dxb_wsjtx_wire_file "$1" "$(app_wsjtz_settings_file "$1")"
}
app_wsjtz_command() {
  printf '%s\n' wsjtz "--rig-name=$1"
  case ${DXB_SCREEN_ENV[WSJTZ_STARTUP_MODE]:-manual} in
    auto-call|auto-cq) printf '%s\n' "--startup-mode=${DXB_SCREEN_ENV[WSJTZ_STARTUP_MODE]}" ;;
  esac
  if [[ -n ${DXB_SCREEN_ENV[WSJTZ_DIGITAL_MODE]:-} ]]; then printf '%s\n' "--digital-mode=${DXB_SCREEN_ENV[WSJTZ_DIGITAL_MODE]}"; fi
  if [[ -n ${DXB_SCREEN_ENV[WSJTZ_BAND]:-} ]]; then printf '%s\n' "--band=${DXB_SCREEN_ENV[WSJTZ_BAND]}"; fi
  if [[ -n ${DXB_SCREEN_ENV[WSJTZ_LEVELS]:-} ]]; then printf '%s\n' "--radio-levels=${DXB_SCREEN_ENV[WSJTZ_LEVELS]}"; fi
}

# WSJT-Z packages have a dedicated feed alongside the station image releases.
app_wsjtz_remote_latest() {
  local release pkg
  release=$(_dxb_apps_api "$DXB_GH_API/Dustpan95/DXBerry-Pi/releases/tags/wsjtz-packages") || return 1
  pkg=$(jq -ce '
    select(.tag_name == "wsjtz-packages")
    | [ .assets[] | select(.state == "uploaded")
        | . as $asset | .name | capture("^wsjtz_(?<version>[0-9]+\\.[0-9]+\\.[0-9]+\\+dxb[0-9]+)_arm64\\.deb$")
        | {version, type:"deb", asset:$asset.name, url:$asset.browser_download_url, digest:$asset.digest} ]
    | max_by([.version | scan("[0-9]+") | tonumber])
    | select(.digest? | strings | test("^sha256:[a-f0-9]{64}$"))
    | .sha256 = (.digest | ltrimstr("sha256:")) | del(.digest)
    ' <<< "$release") || return 1
  _dxb_apps_url_ok "$(jq -r .url <<< "$pkg")" || return 1
  printf '%s\n' "$pkg"
}
