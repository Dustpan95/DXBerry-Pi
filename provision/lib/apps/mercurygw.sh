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
app_mercurygw_installed() { dxb_apps_installed mercurygw; }
app_mercurygw_version() { dxb_apps_version mercurygw; }
app_mercurygw_prepare_source() {
  dxb_app_load mercury && app_mercury_prepare_source
}
app_mercurygw_setup_note() { echo "Configure the gateway on the radio card before assigning it."; }
app_mercurygw_unit() { dxb_app_session_unit mercurygw "$1"; }
app_mercurygw_wire() { return 0; }
app_mercurygw_unwire() { return 0; }
app_mercurygw_companions() { printf 'dxberry-mercury-gateway@%s.service\n' "$1"; }
app_mercurygw_command() {
  # Only this radio's rigctld crosses into the private modem network.
  printf '%s\n' /usr/bin/python3 "$DXB_LIB/mercury_gateway.py" bridge "$1"
}
