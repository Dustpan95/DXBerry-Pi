#!/bin/bash
app_satdump_kind() { echo service; }
app_satdump_label() { echo 'SatDump satellite decoder'; }
app_satdump_installed() { dxb_apps_installed satdump; }
app_satdump_version() { dxb_apps_version satdump; }
app_satdump_open() { echo '{"kind":"url","port":8085,"path":"/"}'; }
app_satdump_setup_note() { echo 'Start the satellite desktop in Receiver settings. Choose an SDR for live reception or open a recorded pass.'; }
app_satdump_install_extra() {
  getent passwd dxbsat >/dev/null || useradd --system --user-group --no-create-home --home-dir /var/lib/dxberry-satellite --shell /usr/sbin/nologin dxbsat || return 6
  dxb_webproxy_install && dxb_webproxy_site satdump
}
app_satdump_remove_extra() {
  "$DXB_SYSTEMCTL" disable --now dxberry-satellite.service || return 6
  dxb_webproxy_site_remove satdump
}
