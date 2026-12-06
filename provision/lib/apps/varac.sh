#!/bin/bash
# shellcheck shell=bash
app_varac_kind() { echo radio; }
app_varac_session() { echo yes; }
app_varac_label() { echo VarAC; }
app_varac_multi() { echo no; }
app_varac_audio() { echo pulse; }
app_varac_screen() { echo yes; }
app_varac_needs_service_restart() { echo no; }
app_varac_installed() { dxb_apps_installed varac; }
app_varac_version() { dxb_apps_version varac; }
app_varac_unit() { dxb_app_session_unit varac "$1"; }
app_varac_wire() { return 0; }   # PulseAudio is supplied by the session.
app_varac_unwire() { return 0; }
# Read just the publisher redirect during a check. Download the ZIP on install.
app_varac_remote_latest() {
  local url=https://www.varac-hamradio.com/download-varac-linux_arm64_raspberrypi target filename
  target=$(_dxb_apps_curl -fsS --head --connect-timeout 10 --max-time 30 -o /dev/null -w '%{redirect_url}' "$url") || return 1
  [[ $target == https://* ]] || return 1
  target=${target%%\?*}
  filename=${target##*/}
  [[ $filename =~ ^VarAC_([0-9]+(\.[0-9]+){2,3})_[A-Za-z0-9_-]+_linux-arm64-raspberrypi\.zip$ ]] || return 1
  jq -cn --arg v "${BASH_REMATCH[1]}" --arg u "$url" '{version:$v, asset:"varac.zip", type:"kit", url:$u, sha256:null}'
}
app_varac_local_version() { python3 "$DXB_LIB/native-archive.py" varac "$1"; }
app_varac_unpack() { python3 "$DXB_LIB/native-archive.py" varac "$1" "$2"; }
app_varac_firstfill() {
  dxb_app_load xara && app_xara_firstfill "$1"
}
app_varac_command() {
  printf '%s\n' /opt/dxberry/bin/dxberry-varac "$1" "${DXB_SCREEN_ENV[VARAC_MODE]:-legacy}" "${DXB_SCREEN_ENV[VARAC_CALL]:-}" "${DXB_SCREEN_ENV[VARAC_GRID]:-}" "${DXB_SCREEN_ENV[VARAC_CAT]:-}"
}
app_varac_setup_note() {
  if ! dxb_apps_installed xara; then
    echo "Install XARA HF under Programs to use the native HF modem."
  else
    local connections
    connections=$(ss -Htnp state established '( sport = :8300 or dport = :8300 )' 2> /dev/null) || connections=''
    if [[ $connections == *'("VarAC",'* && $connections == *'("xara",'* ]]; then
      echo "VarAC is connected to native XARA on the station."
    fi
    echo "Native XARA installed. In Radios, edit your radio and choose the VarAC modem. Use Full wiring, then switch the radio to VarAC. Its log shows Connected to VARA modem when ready."
  fi
}
