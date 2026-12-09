#!/bin/bash
app_openwebrx_kind() { echo service; }
app_openwebrx_label() { echo 'HF spectrum receiver'; }
app_openwebrx_installed() { dxb_apps_installed openwebrx; }
app_openwebrx_version() { dxb_apps_version openwebrx; }
app_openwebrx_open() { echo '{"kind":"url","port":8084,"path":"/"}'; }
app_openwebrx_setup_note() { echo 'Use Receiver settings to select an SDR and create the local OpenWebRX administrator.'; }

app_openwebrx_prepare_source() {
  local apt=${DXB_ETC_APT:-/etc/apt} key=$DXB_SHARE/openwebrx-archive.asc source pin dir
  [[ -s $key ]] || return 6
  source="deb [arch=arm64 signed-by=$key] https://luarvique.github.io/ppa/trixie ./"
  pin=$'Package: openwebrx owrx-connector rtl-connector rtl-tcp-connector soapy-connector libowrx-connector python3-csdr libcsdr0 dream dumphfdl libacars2\nPin: origin luarvique.github.io\nPin-Priority: 700\n\nPackage: *\nPin: origin luarvique.github.io\nPin-Priority: -1'
  dir=${DXB_OPENWEBRX_ETC:-/etc/openwebrx}/openwebrx.conf.d
  mkdir -p "$dir" || return 6
  local cfg=$'[web]\nport=8073\nipv6=false\nbind_address=127.0.0.1'
  dxb_write_if_changed "$dir/dxberry.conf" "$cfg" 644 || [[ $(< "$dir/dxberry.conf") == "$cfg" ]] || return 6
  dxb_write_if_changed "$apt/preferences.d/dxberry-openwebrx" "$pin" 644 || [[ $(< "$apt/preferences.d/dxberry-openwebrx") == "$pin" ]] || return 6
  dxb_write_if_changed "$apt/sources.list.d/dxberry-openwebrx.list" "$source" 644 || [[ $(< "$apt/sources.list.d/dxberry-openwebrx.list") == "$source" ]] || return 6
}
app_openwebrx_install_extra() { dxb_webproxy_install && dxb_webproxy_site openwebrx; }
app_openwebrx_remove_extra() { dxb_webproxy_site_remove openwebrx; }
