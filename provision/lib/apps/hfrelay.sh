#!/bin/bash
# An optional application that uses the existing Dire Wolf session on its radio.
app_hfrelay_kind() { echo service; }
app_hfrelay_label() { echo 'HF Relay Messenger'; }
app_hfrelay_installed() { dxb_apps_installed hfrelay; }
app_hfrelay_version() { dxb_apps_version hfrelay; }
app_hfrelay_setup_note() { echo 'Open Relay desk for a radio using HF APRS / Packet. Receive monitoring leaves the transmitter idle.'; }
app_hfrelay_remote_latest() {
  local release pkg
  release=$(_dxb_apps_api "$DXB_GH_API/Dustpan95/DXBerry-Pi/releases/tags/hfrelay-packages") || return 1
  pkg=$(jq -ce '
    select(.tag_name=="hfrelay-packages") |
    [.assets[] | select(.state=="uploaded" and (.digest|strings|test("^sha256:[0-9a-f]{64}$"))) | . as $a |
      .name | capture("^hfrelay_(?<v>[0-9]+[.][0-9]+[.][0-9]+[+]dxb[0-9]+)_arm64[.]deb$") |
      {version:.v,asset:$a.name,type:"deb",url:$a.browser_download_url,sha256:($a.digest|ltrimstr("sha256:"))}] |
    max_by([.version|scan("[0-9]+")|tonumber]) | select(.!=null)' <<< "$release") || return 1
  _dxb_apps_url_ok "$(jq -r .url <<< "$pkg")" || return 1
  printf '%s\n' "$pkg"
}


app_hfrelay_remove_extra() {
  "$DXB_SYSTEMCTL" stop 'dxberry-hfrelay@*.service'
}
