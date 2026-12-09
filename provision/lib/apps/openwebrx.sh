#!/bin/bash
app_openwebrx_kind() { echo service; }
app_openwebrx_label() { echo 'HF spectrum receiver'; }
app_openwebrx_installed() { dxb_apps_installed openwebrx; }
app_openwebrx_version() { dxb_apps_version openwebrx; }
app_openwebrx_open() { echo '{"kind":"url","port":8084,"path":"/"}'; }
app_openwebrx_setup_note() { echo 'Use Receiver settings to select an SDR and create the local OpenWebRX administrator.'; }

# Dream uses Debian's FDK AAC decoder. On main-only images consult the signed
# non-free index in a temporary APT state, without adding a system-wide source.
_openwebrx_aac() (
  set -e
  local package=libfdk-aac2t64 work candidate installed
  candidate=$(LC_ALL=C apt-cache policy "$package" | awk '/Candidate:/ { print $2 }')
  [[ -z $candidate || $candidate == '(none)' ]] || exit 0
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  chmod 755 "$work"
  mkdir -p "$work/lists/partial" "$work/download"
  chown _apt "$work/lists/partial" "$work/download"
  printf '%s\n' 'deb [arch=arm64 signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://deb.debian.org/debian trixie non-free' > "$work/source.list"
  local -a scope=(-o "Dir::Etc::sourcelist=$work/source.list" -o Dir::Etc::sourceparts=- -o "Dir::State::lists=$work/lists")
  apt-get "${scope[@]}" update
  candidate=$(LC_ALL=C apt-cache "${scope[@]}" policy "$package" | awk '/Candidate:/ { print $2 }')
  [[ -n $candidate && $candidate != '(none)' ]]
  installed=$(dpkg-query -W -f='${Version}' "$package" 2>/dev/null) || installed=''
  if [[ -n $installed ]] && dpkg --compare-versions "$installed" ge "$candidate"; then exit 0; fi
  cd "$work/download"
  apt-get "${scope[@]}" download "$package=$candidate"
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ./*.deb
)

app_openwebrx_prepare_source() {
  local apt=${DXB_ETC_APT:-/etc/apt} key=$DXB_SHARE/openwebrx-archive.asc source pin dir
  [[ -s $key ]] || return 6
  _openwebrx_aac || return 6
  source="deb [arch=arm64 signed-by=$key] https://luarvique.github.io/ppa/trixie ./"
  pin=$'Package: openwebrx owrx-connector rtl-connector rtl-tcp-connector soapy-connector libowrx-connector python3-csdr libcsdr0 dream dumphfdl libacars2\nPin: origin luarvique.github.io\nPin-Priority: 700\n\nPackage: *\nPin: origin luarvique.github.io\nPin-Priority: -1'
  dir=${DXB_OPENWEBRX_ETC:-/etc/openwebrx}/openwebrx.conf.d
  mkdir -p "$dir" || return 6
  local cfg=$'[web]\nport=8073\nipv6=false\nbind_address=127.0.0.1'
  dxb_write_if_changed "$dir/dxberry.conf" "$cfg" 644 || [[ $(< "$dir/dxberry.conf") == "$cfg" ]] || return 6
  dxb_write_if_changed "$apt/preferences.d/dxberry-openwebrx" "$pin" 644 || [[ $(< "$apt/preferences.d/dxberry-openwebrx") == "$pin" ]] || return 6
  dxb_write_if_changed "$apt/sources.list.d/dxberry-openwebrx.list" "$source" 644 || [[ $(< "$apt/sources.list.d/dxberry-openwebrx.list") == "$source" ]] || return 6
  if [[ $(dpkg-query -W -f='${Status}' openwebrx 2>/dev/null) != 'install ok installed' ]]; then
    # The Debian maintainer script enables and starts the receiver on first install.
    # Keep it idle until the operator selects an SDR. A failed install can retry.
    local guard
    guard=$(_openwebrx_install_guard)
    mkdir -p "$(dirname "$guard")" || return 6
    cfg=$(printf '[Unit]\nConditionPathExists=!%s' "$guard")
    dxb_write_if_changed "$guard" "$cfg" 644 || [[ $(< "$guard") == "$cfg" ]] || return 6
  fi
}
_openwebrx_install_guard() { printf '%s/openwebrx.service.d/70-dxberry-install.conf\n' "${DXB_SYSTEMD_DIR:-/etc/systemd/system}"; }
_openwebrx_finish_install() {
  local guard
  guard=$(_openwebrx_install_guard)
  [[ -f $guard ]] || return 0
  "${DXB_SYSTEMCTL:-systemctl}" disable openwebrx.service || return 6
  rm -f "$guard" || return 6
  "${DXB_SYSTEMCTL:-systemctl}" daemon-reload
}
app_openwebrx_install_extra() { _openwebrx_finish_install && dxb_webproxy_install && dxb_webproxy_site openwebrx; }
app_openwebrx_remove_extra() { dxb_webproxy_site_remove openwebrx; }
