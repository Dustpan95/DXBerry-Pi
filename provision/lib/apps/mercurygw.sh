#!/bin/bash
# The gateway and the interactive application share the Mercury package. The
# gateway has its own radio assignment, operator settings and network namespace.
app_mercurygw_kind() { echo radio; }
app_mercurygw_session() { echo yes; }
app_mercurygw_label() { echo "Mercury HF Gateway"; }
app_mercurygw_multi() { echo yes; }
app_mercurygw_audio() { echo pulse; }
app_mercurygw_screen() { echo no; }
app_mercurygw_open() { echo '{"kind":"gateway"}'; }
app_mercurygw_needs_service_restart() { echo no; }
app_mercurygw_installed() { dxb_apps_installed mercury; }
app_mercurygw_version() { dxb_apps_version mercury; }
app_mercurygw_setup_note() { echo "Install or update Mercury HF to supply the native modem. Configure the gateway on the radio card before assigning it."; }
app_mercurygw_unit() { dxb_app_session_unit mercurygw "$1"; }
app_mercurygw_wire() { return 0; }
app_mercurygw_unwire() { return 0; }
app_mercurygw_companions() { printf 'dxberry-mercury-gateway@mercurygw-%s.service\n' "$1"; }
app_mercurygw_command() {
  # Only this radio's rigctld crosses into the private modem network.
  printf '%s\n' socat "UNIX-LISTEN:$(dxb_screen_dir "mercurygw-$1")/cat,fork,mode=0600" "TCP4:${DXB_SCREEN_ENV[RIGCTLD]}"
}
