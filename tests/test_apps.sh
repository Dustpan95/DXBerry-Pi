#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016,SC2034,SC2317
source "$DXB_LIB/common.sh"
source "$DXB_LIB/config.sh"
source "$DXB_LIB/gps.sh"
source "$DXB_LIB/radio.sh"
source "$DXB_LIB/update.sh"
source "$DXB_LIB/apps.sh"
source "$DXB_ROOT/tests/fixtures/apps.sh"

# ap_module NAME BODY: a program module NAME in a directory of its own (DXB_APPS_DIR points there).
# Run the test's body in a subshell: the module's functions must not outlive the test.
ap_module() {
  export DXB_APPS_DIR=$TEST_TMP/mods
  mkdir -p "$DXB_APPS_DIR"
  printf '%s\n' "$2" > "$DXB_APPS_DIR/$1.sh"
}

test_apps_tsv_has_every_program_once() {
  fx_apps_env
  local f names=()
  for f in "$DXB_APPS_DIR"/*.sh; do f=${f##*/}; names+=("${f%.sh}"); done
  assert_eq "$(dxb_apps_rows | jq -r '.[].name' | LC_ALL=C sort)" "$(printf '%s\n' "${names[@]}" | LC_ALL=C sort)"
  assert_eq "$(dxb_apps_row js8call | jq -c .packages)" '["libxcb-cursor0","pulseaudio"]'
  dxb_apps_row nope > /dev/null 2>&1; assert_eq "$?" "3"
}

test_apps_rows_carry_every_column() {
  fx_apps_env
  assert_eq "$(dxb_apps_row flrig | jq -c .)" \
    '{"name":"flrig","label":"flrig","kind":"rigcontrol","source":"apt:flrig","packages":[],"description":"Rig control with your radio'\''s full front panel"}'
  # no nginx: it comes only through dxb_webproxy_install, inside its policy-rc.d guard (Task 12)
  assert_eq "$(dxb_apps_row wavelog | jq -r '.packages | join(" ")')" "php-fpm php-mysql php-curl php-mbstring php-xml php-zip php-gd mariadb-server"
  assert_eq "$(dxb_apps_rows | jq 'length == (map(.name) | unique | length)')" true
}

test_apps_source_parses_every_kind() {
  fx_apps_env
  assert_eq "$(_dxb_apps_source js8call | jq -c '{type, repo, patterns: (.patterns | map(.type))}')" \
    '{"type":"github","repo":"JS8Call-improved/JS8Call-improved","patterns":["deb","appimage"]}'
  assert_eq "$(_dxb_apps_source js8call | jq -r '.patterns[0].re')" '^js8call_[0-9.]+_arm64\.deb$'
  assert_eq "$(_dxb_apps_source fldigi | jq -c '{type, package}')" '{"type":"apt","package":"fldigi"}'
  assert_eq "$(_dxb_apps_source wavelog | jq -c '{type, repo}')" '{"type":"tag","repo":"wavelog/wavelog"}'
  assert_eq "$(_dxb_apps_source graywolf | jq -r .type)" "builtin"
}

test_apps_latest_prefers_deb_then_appimage_and_reads_checksums() {
  fx_apps_env
  ap_release JS8Call-improved/JS8Call-improved v3.0.3 JS8Call-v3.0.3-aarch64.AppImage
  assert_eq "$(dxb_apps_latest js8call | jq -c '{version, type, asset, sha256}')" \
    '{"version":"3.0.3","type":"appimage","asset":"JS8Call-v3.0.3-aarch64.AppImage","sha256":null}'
  ap_release WSJTX/wsjtx v3.0.2 wsjtx-3.0.2-linux-aarch64.deb wsjtx-3.0.2-linux-x86_64.deb SHA256SUMS
  printf '%s  wsjtx-3.0.2-linux-aarch64.deb\n' "$(printf a%.0s {1..64})" > "$TEST_TMP/http/SHA256SUMS"
  assert_eq "$(dxb_apps_latest wsjtx | jq -r '.type + " " + (.sha256 | .[0:4])')" "deb aaaa"
}

test_apps_latest_takes_the_deb_when_both_are_published() {
  fx_apps_env
  ap_release JS8Call-improved/JS8Call-improved v3.0.2 JS8Call-v3.0.2-aarch64.AppImage js8call_3.0.2_arm64.deb js8call_3.0.2_arm64.deb.sha256
  printf '%s *js8call_3.0.2_arm64.deb\n' "$(printf B%.0s {1..64})" > "$TEST_TMP/http/js8call_3.0.2_arm64.deb.sha256"
  assert_eq "$(dxb_apps_latest js8call | jq -c '{version, type, asset, url}')" \
    '{"version":"3.0.2","type":"deb","asset":"js8call_3.0.2_arm64.deb","url":"http://dl/js8call_3.0.2_arm64.deb"}'
  # a checksum is compared in lowercase whatever case it was published in
  assert_eq "$(dxb_apps_latest js8call | jq -r '.sha256 | .[0:4]')" "bbbb"
}

test_apps_latest_tag_apt_and_unreadable() {
  fx_apps_env
  ap_release wavelog/wavelog 2.1.2
  assert_eq "$(dxb_apps_latest wavelog | jq -c .)" \
    '{"version":"2.1.2","asset":"wavelog-2.1.2.tar.gz","type":"tarball","url":"https://github.com/wavelog/wavelog/archive/refs/tags/2.1.2.tar.gz","sha256":null}'
  AP_CANDIDATE=1:4.2.06+ds-1
  assert_eq "$(dxb_apps_latest fldigi | jq -c '{version, type, asset}')" '{"version":"1:4.2.06+ds-1","type":"apt","asset":"fldigi"}'
  AP_CANDIDATE=''
  dxb_apps_latest fldigi > /dev/null 2>&1; assert_eq "$?" "1"
  # no release list, or a release with no asset for this Pi
  dxb_apps_latest wsjtx > /dev/null 2>&1; assert_eq "$?" "1"
  ap_release WSJTX/wsjtx v3.0.2 wsjtx-3.0.2-linux-x86_64.deb
  dxb_apps_latest wsjtx > /dev/null 2>&1; assert_eq "$?" "1"
  # a checksum file that is published but cannot be read is not "no checksum"
  ap_release WSJTX/wsjtx v3.0.2 wsjtx-3.0.2-linux-aarch64.deb SHA256SUMS
  dxb_apps_latest wsjtx > /dev/null 2>&1; assert_eq "$?" "1"
  dxb_apps_latest graywolf > /dev/null 2>&1; assert_eq "$?" "1"
  assert_eq "$(tr '\n' ' ' < "$TEST_TMP/curl-calls")" \
    "curl http://gh/wavelog/wavelog/releases/latest curl http://gh/WSJTX/wsjtx/releases/latest curl http://gh/WSJTX/wsjtx/releases/latest curl http://gh/WSJTX/wsjtx/releases/latest curl http://dl/SHA256SUMS "
}

test_apps_install_upstream_deb_verifies_then_installs_with_apt() {
  fx_apps_env
  ap_release WSJTX/wsjtx v3.0.2 wsjtx-3.0.2-linux-aarch64.deb
  echo deb-bytes > "$TEST_TMP/http/wsjtx-3.0.2-linux-aarch64.deb"
  assert_ok dxb_apps_install wsjtx > "$TEST_TMP/out"
  assert_contains "$(cat "$TEST_TMP/out")" "no checksum published for wsjtx-3.0.2-linux-aarch64.deb"
  assert_contains "$(cat "$TEST_TMP/calls")" "apt-get install -y --no-install-recommends --no-upgrade tigervnc-standalone-server openbox socat"
  assert_contains "$(cat "$TEST_TMP/calls")" "apt-get install -y --no-install-recommends $DXB_APPS_WORK/wsjtx-3.0.2-linux-aarch64.deb"
}

test_apps_install_checks_the_published_checksum_and_cleans_up() {
  fx_apps_env
  ap_release WSJTX/wsjtx v3.0.2 wsjtx-3.0.2-linux-aarch64.deb SHA256SUMS
  echo deb-bytes > "$TEST_TMP/http/wsjtx-3.0.2-linux-aarch64.deb"
  printf '%s  wsjtx-3.0.2-linux-aarch64.deb\n' "$(sha256sum < "$TEST_TMP/http/wsjtx-3.0.2-linux-aarch64.deb" | cut -d' ' -f1)" > "$TEST_TMP/http/SHA256SUMS"
  assert_ok dxb_apps_install wsjtx > "$TEST_TMP/out"
  assert_not_contains "$(cat "$TEST_TMP/out")" "no checksum"
  assert_contains "$(cat "$TEST_TMP/out")" "checksum ok"
  # every apt call waits out a busy lock, and the program's packages come before its file
  assert_eq "$(grep -c 'DPkg::Lock::Timeout=120' "$TEST_TMP/calls")" "$(grep -c '^apt-get' "$TEST_TMP/calls")"
  assert_eq "$(grep '^apt-get install' "$TEST_TMP/calls" | tail -1 | grep -c 'aarch64.deb')" "1"
  [[ ! -e $DXB_APPS_WORK/wsjtx-3.0.2-linux-aarch64.deb ]] || _fail "the download was left behind"
}

test_apps_install_refuses_a_file_that_fails_its_checksum() {
  fx_apps_env
  ap_release WSJTX/wsjtx v3.0.2 wsjtx-3.0.2-linux-aarch64.deb SHA256SUMS
  echo deb-bytes > "$TEST_TMP/http/wsjtx-3.0.2-linux-aarch64.deb"
  printf '%s  wsjtx-3.0.2-linux-aarch64.deb\n' "$(printf 0%.0s {1..64})" > "$TEST_TMP/http/SHA256SUMS"
  dxb_apps_install wsjtx > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "aarch64.deb"   # never handed to apt
}

test_apps_install_download_or_apt_failure_changes_nothing() {
  fx_apps_env
  ap_release WSJTX/wsjtx v3.0.2 wsjtx-3.0.2-linux-aarch64.deb
  dxb_apps_install wsjtx > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_contains "$(cat "$TEST_TMP/out")" "download"
  echo deb-bytes > "$TEST_TMP/http/wsjtx-3.0.2-linux-aarch64.deb"
  echo --no-upgrade > "$TEST_TMP/apt-fail-on"
  dxb_apps_install wsjtx > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "aarch64.deb"
  dxb_apps_install nope > /dev/null 2>&1; assert_eq "$?" "3"
}

test_apps_install_debian_program_and_update_mode() {
  fx_apps_env
  assert_ok dxb_apps_install fldigi > "$TEST_TMP/out"
  assert_contains "$(cat "$TEST_TMP/calls")" "apt-get install -y --no-install-recommends --no-upgrade tigervnc-standalone-server openbox socat xauth pulseaudio fldigi"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "only-upgrade"
  assert_eq "$(cat "$TEST_TMP/curl-calls")" ""
  # update mode (Ruling A): the program's own package is upgraded, the shared ones only kept
  : > "$TEST_TMP/calls"; AP_INSTALLED=fldigi
  assert_ok dxb_apps_install fldigi update > "$TEST_TMP/out"
  assert_contains "$(cat "$TEST_TMP/calls")" "apt-get install -y --no-install-recommends --only-upgrade fldigi"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "xauth pulseaudio fldigi"
  # nothing to upgrade when it is not installed
  : > "$TEST_TMP/calls"; AP_INSTALLED=''
  dxb_apps_install fldigi update > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "only-upgrade"
}

test_apps_install_service_skips_the_session_packages() {
  fx_apps_env
  # a stand-in module: the real one's set-up (database, web site) is test_app_wavelog.sh's
  ap_module wavelog 'app_wavelog_kind() { echo service; }'
  ap_release wavelog/wavelog 2.1.2
  mkdir -p "$TEST_TMP/src/wavelog-2.1.2"; echo '<?php' > "$TEST_TMP/src/wavelog-2.1.2/index.php"
  mkdir -p "$TEST_TMP/http/wavelog/wavelog/archive/refs/tags"
  tar -czf "$TEST_TMP/http/wavelog/wavelog/archive/refs/tags/2.1.2.tar.gz" -C "$TEST_TMP/src" wavelog-2.1.2
  assert_ok dxb_apps_install wavelog > "$TEST_TMP/out"
  assert_contains "$(cat "$TEST_TMP/calls")" "apt-get install -y --no-install-recommends --no-upgrade php-fpm"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "tigervnc"
  assert_eq "$(cat "$DXB_APPS_OPT/wavelog/VERSION")" "2.1.2"
  assert_eq "$(cat "$DXB_APPS_OPT/wavelog/index.php")" "<?php"
}

test_apps_install_tarball_keeps_what_the_module_names() {
  (
    fx_apps_env
    ap_module wavelog 'app_wavelog_kind() { echo service; }
app_wavelog_keep() { printf "%s\n" application/config/config.php userdata; }'
    mkdir -p "$DXB_APPS_OPT/wavelog/application/config" "$DXB_APPS_OPT/wavelog/userdata"
    echo mine > "$DXB_APPS_OPT/wavelog/application/config/config.php"; echo pic > "$DXB_APPS_OPT/wavelog/userdata/x"
    echo old > "$DXB_APPS_OPT/wavelog/index.php"
    ap_release wavelog/wavelog 2.1.3
    mkdir -p "$TEST_TMP/src/wavelog-2.1.3/application/config" "$TEST_TMP/http/wavelog/wavelog/archive/refs/tags"
    echo new > "$TEST_TMP/src/wavelog-2.1.3/index.php"; echo stock > "$TEST_TMP/src/wavelog-2.1.3/application/config/config.php"
    tar -czf "$TEST_TMP/http/wavelog/wavelog/archive/refs/tags/2.1.3.tar.gz" -C "$TEST_TMP/src" wavelog-2.1.3
    assert_ok dxb_apps_install wavelog update > /dev/null
    assert_eq "$(cat "$DXB_APPS_OPT/wavelog/index.php")" "new"
    assert_eq "$(cat "$DXB_APPS_OPT/wavelog/application/config/config.php")" "mine"
    assert_eq "$(cat "$DXB_APPS_OPT/wavelog/userdata/x")" "pic"
    assert_eq "$(dxb_apps_version wavelog)" "2.1.3"
    # removing it keeps the same files, and counts it as not installed
    assert_ok dxb_apps_remove wavelog > /dev/null
    assert_eq "$(cat "$DXB_APPS_OPT/wavelog/application/config/config.php")" "mine"
    assert_eq "$(cat "$DXB_APPS_OPT/wavelog/userdata/x")" "pic"
    [[ ! -e $DXB_APPS_OPT/wavelog/index.php ]] || _fail "the program's own files were kept"
    assert_fails dxb_apps_installed wavelog
  )
}

test_apps_install_appimage_unpacks_and_replaces_the_old_deb() {
  local DXB_SYSTEMD_RUN=ap_systemd_run
  fx_apps_env
  ap_release JS8Call-improved/JS8Call-improved v3.0.3 JS8Call-v3.0.3-aarch64.AppImage
  echo appimage > "$TEST_TMP/http/JS8Call-v3.0.3-aarch64.AppImage"
  AP_INSTALLED=js8call=3.0.2
  assert_ok dxb_apps_install js8call update > "$TEST_TMP/out"
  [[ -f $DXB_APPS_OPT/js8call/squashfs-root/AppRun ]] || _fail "the AppImage was not unpacked into $DXB_APPS_OPT/js8call"
  assert_eq "$(cat "$DXB_APPS_OPT/js8call/VERSION")" "3.0.3"
  # the 3.0.2 package would otherwise still be what runs
  assert_contains "$(cat "$TEST_TMP/calls")" "apt-get remove -y js8call"
  AP_INSTALLED=''
  assert_ok dxb_apps_installed js8call
  assert_eq "$(dxb_apps_version js8call)" "3.0.3"
}

# A downloaded AppImage never runs as root: it unpacks itself as dxbapps in a transient unit
# (systemd-run --wait: whatever it leaves running is killed when the unit ends), in a directory of
# dxbapps' own, and root then takes the tree over (no setuid/setgid bits, owned by root).
test_apps_install_appimage_unpacks_as_dxbapps_never_as_root() {
  local DXB_SYSTEMD_RUN=ap_systemd_run
  fx_apps_env
  ap_release JS8Call-improved/JS8Call-improved v3.0.3 JS8Call-v3.0.3-aarch64.AppImage
  echo appimage > "$TEST_TMP/http/JS8Call-v3.0.3-aarch64.AppImage"
  assert_ok dxb_apps_install js8call > "$TEST_TMP/out"
  assert_eq "$(grep -c -- '--appimage-extract' "$TEST_TMP/calls")" \
    "$(grep -c '^systemd-run --quiet --wait --pipe --collect -p User=dxbapps -p Group=dxbapps -p KillMode=control-group .* -- .*--appimage-extract$' "$TEST_TMP/calls")"
  assert_eq "$(grep -c '^runuser' "$TEST_TMP/calls")" "0"
  assert_contains "$(cat "$TEST_TMP/calls")" "chown -R root:root $DXB_APPS_OPT/.js8call.new/squashfs-root"
  assert_eq "$(stat -c %a "$DXB_APPS_OPT/js8call/squashfs-root/helper")" "755"
  assert_eq "$(stat -c %a "$DXB_APPS_OPT/js8call/squashfs-root/AppRun")" "755"
  [[ ! -e $DXB_APPS_WORK ]] || _fail "the work directory was left behind"
}

# On the Pi the state directory is 0700 root, so dxbapps unpacks in a fresh directory of its own
# outside it (DXB_APPS_EXTRACT_BASE), with that directory as HOME (never /root); the directory is
# gone afterwards, also when the unpacking fails.
test_apps_appimage_unpacks_outside_the_state_dir_with_its_own_home() {
  local line x DXB_SYSTEMD_RUN=ap_systemd_run
  fx_apps_env
  ap_release JS8Call-improved/JS8Call-improved v3.0.3 JS8Call-v3.0.3-aarch64.AppImage
  echo appimage > "$TEST_TMP/http/JS8Call-v3.0.3-aarch64.AppImage"
  assert_ok dxb_apps_install js8call > /dev/null
  line=$(grep -- '--appimage-extract' "$TEST_TMP/calls")
  [[ $line =~ \ --working-directory=([^ ]+)\ --setenv=HOME=([^ ]+)\ --\ ([^ ]+)\ --appimage-extract$ ]] || { _fail "unexpected extraction call: $line"; return; }
  x=${BASH_REMATCH[1]}
  assert_eq "${BASH_REMATCH[2]}" "$x"
  assert_eq "${BASH_REMATCH[3]}" "$x/JS8Call-v3.0.3-aarch64.AppImage"
  [[ $x == "$DXB_APPS_EXTRACT_BASE"/?* && $x != "$DXB_STATE_DIR"* ]] || _fail "extracted in $x"
  assert_contains "$(cat "$TEST_TMP/calls")" "chown -R dxbapps:dxbapps $x"
  [[ ! -e $x ]] || _fail "$x was left behind"
  [[ -f $DXB_APPS_OPT/js8call/squashfs-root/AppRun ]] || _fail "not unpacked into $DXB_APPS_OPT/js8call"
  # the download directory stays root's alone
  ap_release WSJTX/wsjtx v3.0.2 wsjtx-3.0.2-linux-aarch64.deb
  echo deb-bytes > "$TEST_TMP/http/wsjtx-3.0.2-linux-aarch64.deb"
  dxb_apps_download "$(dxb_apps_latest wsjtx)" > /dev/null
  assert_eq "$(stat -c %a "$DXB_APPS_WORK")" "700"
  assert_eq "$(stat -c %a "$DXB_APPS_WORK/wsjtx-3.0.2-linux-aarch64.deb")" "600"
  # a failed unpack leaves no directory behind either (8: the packages it needs went in)
  AP_EXTRACT_RC=1; rm -rf "$DXB_APPS_OPT/js8call"
  dxb_apps_install js8call > "$TEST_TMP/out" 2>&1; assert_eq "$?" "8"
  assert_contains "$(cat "$TEST_TMP/out")" "JS8Call-v3.0.3-aarch64.AppImage could not be unpacked"
  assert_eq "$(ls -A "$DXB_APPS_EXTRACT_BASE")" ""
}

# Nothing dxbapps runs can turn the unpacking into root changing files elsewhere: the extraction
# ends with its unit (no process of it is left), the directory is root's before anything in it is
# looked at (its parent is root's all along, so dxbapps cannot rename it either), and a
# squashfs-root that is a symlink is refused - the place it points to is never moved or chmodded.
test_apps_appimage_refuses_a_symlink_and_takes_the_directory_first() {
  local w v=$TEST_TMP/victim calls DXB_SYSTEMD_RUN=ap_systemd_run
  fx_apps_env
  ap_release JS8Call-improved/JS8Call-improved v3.0.3 JS8Call-v3.0.3-aarch64.AppImage
  echo appimage > "$TEST_TMP/http/JS8Call-v3.0.3-aarch64.AppImage"
  mkdir -p "$v"; : > "$v/shadow"; chmod 644 "$v/shadow"; : > "$v/sudo"; chmod 4755 "$v/sudo"; chmod 755 "$v"
  AP_EXTRACT_SYMLINK=$v
  dxb_apps_install js8call > "$TEST_TMP/out" 2>&1; assert_eq "$?" "8"
  assert_contains "$(cat "$TEST_TMP/out")" "JS8Call-v3.0.3-aarch64.AppImage could not be unpacked"
  assert_eq "$(stat -c %a "$v/shadow") $(stat -c %a "$v/sudo") $(stat -c %a "$v")" "644 4755 755"
  [[ -e $DXB_APPS_OPT/js8call ]] && _fail "a symlinked squashfs-root was put in place"
  calls=$(cat "$TEST_TMP/calls")
  w=$(sed -n 's/.* --working-directory=\([^ ]*\) .*/\1/p' <<< "$calls")
  [[ -n $w ]] || { _fail "no extraction call: $calls"; return; }
  # the unpacking, then root takes the directory (never following a symlink), then nothing more
  assert_eq "$(grep -n -e '^systemd-run' -e "^chown -R -h root:root $w\$" <<< "$calls" | cut -d: -f2- | cut -c1-24)" \
    "$(printf '%s\n' "systemd-run --quiet --wa" "chown -R -h root:root $w" | cut -c1-24)"
  assert_not_contains "$calls" "chown -R root:root $DXB_APPS_OPT"
  assert_eq "$(ls -A "$DXB_APPS_EXTRACT_BASE")" ""
  # a good unpacking: the same takeover comes before the move
  fx_apps_env
  ap_release JS8Call-improved/JS8Call-improved v3.0.3 JS8Call-v3.0.3-aarch64.AppImage
  echo appimage > "$TEST_TMP/http/JS8Call-v3.0.3-aarch64.AppImage"
  assert_ok dxb_apps_install js8call > "$TEST_TMP/out"
  calls=$(cat "$TEST_TMP/calls")
  w=$(sed -n 's/.* --working-directory=\([^ ]*\) .*/\1/p' <<< "$calls")
  assert_eq "$(grep -e '^systemd-run.*--appimage-extract' -e "^chown -R -h root:root $w\$" -e "^chown -R root:root $DXB_APPS_OPT/" <<< "$calls" | cut -c1-12)" \
    "$(printf '%s\n' "systemd-run " "chown -R -h " "chown -R roo")"
}

test_apps_https_downloads_never_follow_a_redirect_to_http() {
  fx_apps_env; DXB_GH_API=https://gh
  mkdir -p "$TEST_TMP/http/WSJTX/wsjtx/releases"
  jq -n '{tag_name: "v3.0.2", assets: [{name: "wsjtx-3.0.2-linux-aarch64.deb", browser_download_url: "https://dl/wsjtx-3.0.2-linux-aarch64.deb"},
    {name: "SHA256SUMS", browser_download_url: "https://dl/SHA256SUMS"}]}' > "$TEST_TMP/http/WSJTX/wsjtx/releases/latest"
  echo deb-bytes > "$TEST_TMP/http/wsjtx-3.0.2-linux-aarch64.deb"
  printf '%s  wsjtx-3.0.2-linux-aarch64.deb\n' "$(sha256sum < "$TEST_TMP/http/wsjtx-3.0.2-linux-aarch64.deb" | cut -d' ' -f1)" > "$TEST_TMP/http/SHA256SUMS"
  assert_ok dxb_apps_install wsjtx > /dev/null
  assert_eq "$(grep -c 'https://' "$TEST_TMP/curl-args")" "3"
  assert_eq "$(grep -c -- '--proto =https --proto-redir =https .*https://' "$TEST_TMP/curl-args")" "3"
  # a plain http:// stand-in is fetched as it is
  fx_apps_env
  ap_release WSJTX/wsjtx v3.0.2 wsjtx-3.0.2-linux-aarch64.deb
  dxb_apps_latest wsjtx > /dev/null
  assert_not_contains "$(cat "$TEST_TMP/curl-args")" "--proto"
}

# ap_forged_release URL [SUMS_URL]: a WSJT-X release whose asset (and SHA256SUMS) download from URL.
ap_forged_release() {
  mkdir -p "$TEST_TMP/http/WSJTX/wsjtx/releases"
  jq -n --arg u "$1" --arg s "${2:-}" '{tag_name: "v3.0.2", assets: ([{name: "wsjtx-3.0.2-linux-aarch64.deb", browser_download_url: $u}]
    + (if $s == "" then [] else [{name: "SHA256SUMS", browser_download_url: $s}] end))}' > "$TEST_TMP/http/WSJTX/wsjtx/releases/latest"
}

test_apps_latest_refuses_urls_that_are_not_https() {
  local u
  fx_apps_env
  echo deb-bytes > "$TEST_TMP/http/wsjtx-3.0.2-linux-aarch64.deb"
  for u in -o/etc/passwd file:///etc/passwd ' http://dl/x'; do
    ap_forged_release "$u"; : > "$TEST_TMP/curl-calls"
    dxb_apps_latest wsjtx > /dev/null 2>&1; assert_eq "$?" "1"
    dxb_apps_install wsjtx > /dev/null 2>&1; assert_eq "$?" "6"
    assert_eq "$(grep -vc '/releases/latest$' "$TEST_TMP/curl-calls")" "0"
  done
  # the checksum file's URL too
  ap_forged_release http://dl/wsjtx-3.0.2-linux-aarch64.deb file:///etc/passwd
  dxb_apps_latest wsjtx > /dev/null 2>&1; assert_eq "$?" "1"
  # the tests' http:// stand-in works only because the configured API is http://; against an
  # https:// API an http:// asset is refused
  ap_forged_release http://dl/wsjtx-3.0.2-linux-aarch64.deb
  assert_ok dxb_apps_latest wsjtx > /dev/null
  DXB_GH_API=https://gh
  dxb_apps_latest wsjtx > /dev/null 2>&1; assert_eq "$?" "1"
  ap_forged_release https://dl/wsjtx-3.0.2-linux-aarch64.deb
  assert_eq "$(dxb_apps_latest wsjtx | jq -r .url)" "https://dl/wsjtx-3.0.2-linux-aarch64.deb"
}

# 8, not 6, once something changed: the shared packages went in, then the program did not
test_apps_install_exit_8_when_packages_went_in_but_the_program_did_not() {
  fx_apps_env
  ap_release WSJTX/wsjtx v3.0.2 wsjtx-3.0.2-linux-aarch64.deb
  echo deb-bytes > "$TEST_TMP/http/wsjtx-3.0.2-linux-aarch64.deb"
  echo "$DXB_APPS_WORK/wsjtx-3.0.2-linux-aarch64.deb" > "$TEST_TMP/apt-fail-on"
  dxb_apps_install wsjtx > "$TEST_TMP/out" 2>&1; assert_eq "$?" "8"
  # with every shared package already there, nothing changed: 6
  : > "$TEST_TMP/calls"; AP_INSTALLED='tigervnc-standalone-server openbox socat xauth wmctrl'
  dxb_apps_install wsjtx > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "--no-upgrade"
  # only the missing ones are asked for
  : > "$TEST_TMP/calls"; AP_INSTALLED='openbox'
  dxb_apps_install wsjtx > /dev/null 2>&1
  assert_contains "$(cat "$TEST_TMP/calls")" "--no-upgrade tigervnc-standalone-server socat xauth wmctrl -o"
}

test_apps_remove_exit_8_after_stopping_sessions() {
  fx_apps_env
  AP_INSTALLED=fldigi; echo remove > "$TEST_TMP/apt-fail-on"
  echo dxberry-screen@fldigi-radio2.service >> "$TEST_TMP/active"
  dxb_apps_remove fldigi > /dev/null 2>&1; assert_eq "$?" "8"
  : > "$TEST_TMP/active"; echo enabled > "$TEST_TMP/enabled-dxberry-screen@fldigi-radio1.service"
  dxb_apps_remove fldigi > /dev/null 2>&1; assert_eq "$?" "8"
}

test_apps_fetch_install_places_a_bare_binary() {
  fx_apps_env
  ap_release pflarue/ardop v1.0.4.1.3 ardopcf_arm_Linux_64 ardopcf_amd64_Linux_64
  echo elf > "$TEST_TMP/http/ardopcf_arm_Linux_64"
  assert_ok dxb_apps_fetch_install ardop 'github:pflarue/ardop:bin=^ardopcf_arm_Linux_64$' ardopcf > /dev/null
  assert_eq "$(stat -c %a "$DXB_APPS_OPT/ardop/ardopcf")" "755"
  assert_eq "$(cat "$DXB_APPS_OPT/ardop/VERSION")" "1.0.4.1.3"
  [[ ! -e $DXB_APPS_WORK/ardopcf_arm_Linux_64 ]] || _fail "the download was left behind"
}

test_apps_install_and_remove_refuse_graywolf() {
  fx_apps_env
  dxb_apps_install graywolf > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_contains "$(cat "$TEST_TMP/out")" "Graywolf is part of DXBerry and is updated under Updates"
  dxb_apps_remove graywolf > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_contains "$(cat "$TEST_TMP/out")" "Graywolf is part of DXBerry and is updated under Updates"
  assert_eq "$(cat "$TEST_TMP/calls")" ""
}

test_apps_install_and_remove_run_the_module_hooks() {
  (
    fx_apps_env
    ap_module fldigi 'app_fldigi_install_extra() { echo "extra install $*" >> "$TEST_TMP/calls"; }
app_fldigi_remove_extra() { echo "extra remove $*" >> "$TEST_TMP/calls"; }'
    assert_ok dxb_apps_install fldigi > /dev/null
    assert_contains "$(cat "$TEST_TMP/calls")" "extra install"
    AP_INSTALLED=fldigi
    assert_ok dxb_apps_remove fldigi > /dev/null
    assert_contains "$(cat "$TEST_TMP/calls")" "extra remove"
    # a failing extra step after the program went in is 8, not 6
    ap_module fldigi 'app_fldigi_install_extra() { return 1; }'
    unset -f app_fldigi_remove_extra
    dxb_apps_install fldigi > /dev/null 2>&1; assert_eq "$?" "8"
    # no module at all: install and remove still work
    rm -f "$DXB_APPS_DIR/fldigi.sh"
    assert_ok dxb_apps_install qsstv > /dev/null
  )
}

test_apps_remove_keeps_settings_and_marks() {
  fx_apps_env; mkdir -p "$DXB_APPS_HOME/.config" "$DXB_APPS_STATE/firstfill"; : > "$DXB_APPS_STATE/firstfill/fldigi-radio2"
  AP_INSTALLED=fldigi
  assert_ok dxb_apps_remove fldigi > /dev/null
  assert_contains "$(cat "$TEST_TMP/calls")" "apt-get remove -y fldigi"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "purge"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "remove -y pulseaudio"
  [[ -d $DXB_APPS_HOME/.config && -f $DXB_APPS_STATE/firstfill/fldigi-radio2 ]] || _fail "settings or marks were deleted"
}

test_apps_remove_stops_every_session_and_deletes_the_unpacked_program() {
  fx_apps_env
  mkdir -p "$DXB_APPS_OPT/js8call/squashfs-root"; echo 3.0.3 > "$DXB_APPS_OPT/js8call/VERSION"
  echo dxberry-screen@js8call-radio2.service >> "$TEST_TMP/active"
  assert_ok dxb_apps_remove js8call > /dev/null
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl disable dxberry-screen@js8call-radio1.service"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl stop dxberry-screen@js8call-radio2.service"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl disable dxberry-screen@js8call-radio2.service"
  assert_eq "$(cat "$TEST_TMP/active")" ""
  [[ ! -e $DXB_APPS_OPT/js8call ]] || _fail "$DXB_APPS_OPT/js8call is still there"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "apt-get remove"   # no package was installed
  assert_fails dxb_apps_installed js8call
  assert_eq "$(dxb_apps_version js8call)" ""
  # a package that will not go is 6
  AP_INSTALLED=fldigi; echo remove > "$TEST_TMP/apt-fail-on"
  dxb_apps_remove fldigi > /dev/null 2>&1; assert_eq "$?" "6"
}

test_apps_installed_and_version_follow_the_source() {
  fx_apps_env
  assert_fails dxb_apps_installed fldigi
  assert_eq "$(dxb_apps_version fldigi)" ""
  AP_INSTALLED="fldigi=4.2.06+ds-1 wsjtx=3.0.2"
  assert_ok dxb_apps_installed fldigi
  assert_eq "$(dxb_apps_version fldigi)" "4.2.06+ds-1"
  assert_eq "$(dxb_apps_version wsjtx)" "3.0.2"
  assert_fails dxb_apps_installed wavelog
  mkdir -p "$DXB_APPS_OPT/wavelog"; echo 2.1.2 > "$DXB_APPS_OPT/wavelog/VERSION"
  assert_eq "$(dxb_apps_version wavelog)" "2.1.2"
  dxb_apps_installed nope 2> /dev/null; assert_eq "$?" "3"
  (
    ap_module graywolf 'app_graywolf_version() { echo 0.14.14; }'
    assert_eq "$(dxb_apps_version graywolf)" "0.14.14"
    assert_ok dxb_apps_installed graywolf
  )
}

test_apps_user_ensure_masks_desktop_sound_servers() {
  fx_apps_env
  assert_ok dxb_apps_user_ensure
  assert_contains "$(cat "$TEST_TMP/calls")" "useradd --system --home-dir $DXB_APPS_HOME --create-home --shell /usr/sbin/nologin --groups audio,dialout,dxbscreen dxbapps"
  assert_contains "$(cat "$TEST_TMP/calls")" "usermod -aG dxbscreen,dxbapps dietpi"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl --global mask pulseaudio.socket pulseaudio.service"
}

# masking the desktop sound server is a safeguard, not what the programs need to install: when
# it fails the user step says so and goes on (a warning in provisioning, never a failed apps step)
test_apps_user_ensure_a_failed_sound_server_mask_is_a_warning() (
  fx_apps_env
  ap_mask_fails() { echo "systemctl $*" >> "$TEST_TMP/calls"; [[ $1 != --global ]]; }
  DXB_SYSTEMCTL=ap_mask_fails
  dxb_apps_user_ensure 2> "$TEST_TMP/err"; assert_eq "$?" "0"
  assert_contains "$(cat "$TEST_TMP/err")" "could not mask the desktop sound server"
)

test_apps_user_ensure_is_idempotent() {
  fx_apps_env
  assert_ok dxb_apps_user_ensure
  assert_contains "$(cat "$TEST_TMP/calls")" "groupadd --system dxbscreen"
  assert_eq "$(stat -c %a "$DXB_APPS_HOME")" "750"
  assert_contains "$(cat "$TEST_TMP/calls")" "chown dxbapps:dxbapps $DXB_APPS_HOME"
  : > "$TEST_TMP/calls"
  assert_ok dxb_apps_user_ensure
  assert_not_contains "$(cat "$TEST_TMP/calls")" "useradd"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "groupadd"
  # an existing dxbapps still gets its groups
  assert_contains "$(cat "$TEST_TMP/calls")" "usermod -aG audio,dialout,dxbscreen dxbapps"
  DXB_CONSOLE_USER=pi
  printf 'pi:x:1001:1001::/home/pi:/bin/bash\n' >> "$TEST_TMP/passwd"
  assert_ok dxb_apps_user_ensure
  assert_contains "$(cat "$TEST_TMP/calls")" "usermod -aG dxbscreen,dxbapps pi"
  assert_eq "$(dxb_console_user)" "pi"
  unset DXB_CONSOLE_USER
  assert_eq "$(dxb_console_user)" "dietpi"
}

test_apps_firstfill_marks() {
  fx_apps_env
  assert_fails dxb_apps_firstfill_done wsjtx radio2
  assert_ok dxb_apps_firstfill_mark wsjtx radio2
  assert_ok dxb_apps_firstfill_done wsjtx radio2
  assert_fails dxb_apps_firstfill_done wsjtx radio1
  [[ -f $DXB_APPS_STATE/firstfill/wsjtx-radio2 ]] || _fail "no mark file"
}

test_apps_station_strips_ssid_and_computes_grid() {
  fx_apps_env; DXB_CFG[CALLSIGN]=W0BTE-10; DXB_CFG[LATITUDE]=38.9; DXB_CFG[LONGITUDE]=-94.6
  assert_eq "$(dxb_apps_station)" '{"call":"W0BTE","grid":"EM28qv"}'
}

test_apps_station_grid_from_gps_else_empty() {
  fx_apps_env; DXB_CFG[CALLSIGN]=W0BTE
  assert_eq "$(dxb_apps_station)" '{"call":"W0BTE","grid":""}'
  printf '%s\n' '{"class":"DEVICES","devices":[{"path":"/dev/ttyACM0"}]}' \
    '{"class":"TPV","mode":3,"lat":39.1,"lon":-94.5}' > "$TEST_TMP/gpspipe.out"
  assert_eq "$(dxb_apps_station)" "{\"call\":\"W0BTE\",\"grid\":\"$(dxb_maidenhead 39.1 -94.5)\"}"
  DXB_CFG=()
  assert_eq "$(dxb_apps_station | jq -r .call)" ""
}

test_apps_wiring_maps_ptt_and_ports() {
  fx_apps_env
  assert_eq "$(dxb_apps_wiring radio2 | jq -c '{index, rigctld, card, device, ptt, control, flrig_port}')" \
    '{"index":1,"rigctld":"127.0.0.1:4534","card":"RADIO2","device":"plughw:CARD=RADIO2,DEV=0","ptt":"cat","control":"hamlib","flrig_port":12346}'
}

test_apps_wiring_carries_label_hash_and_every_ptt_method() {
  local m
  fx_apps_env
  assert_eq "$(dxb_apps_wiring radio1 | jq -c '{radio, label, index, ptt, flrig_port}')" \
    '{"radio":"radio1","label":"FT-818","index":0,"ptt":"vox","flrig_port":12345}'
  assert_eq "$(dxb_apps_wiring radio1 | jq -r .hash)" "$(dxb_radio_wire_hash "$(dxb_radio_get radio1)")"
  for m in rigctld:cat cm108:cat gpio:cat vox:vox digirig_tone:vox none:none; do
    DXB_RADIOS=$(jq -c --arg m "${m%%:*}" '.radios.radio1.ptt.method = $m | .radios.radio1.rig.control = "flrig"' <<< "$DXB_RADIOS")
    assert_eq "$(dxb_apps_wiring radio1 | jq -r '.ptt + " " + .control')" "${m#*:} flrig"
  done
  dxb_apps_wiring nope > /dev/null 2>&1; assert_eq "$?" "3"
}


test_apps_hf_packet_uses_the_selected_radio_and_disables_playback_without_ptt() {
  (
    source "$DXB_LIB/apps/hfpacket.sh"
    DXB_APPS_HOME=$TEST_TMP
    dxb_apps_station() { echo '{"call":"N0CALL"}'; }
    dxb_apps_wiring() { jq -nc --arg p "$ptt_mode" '{device:"plughw:CARD=HF,DEV=0",rigctld:"127.0.0.1:4536",ptt:$p}'; }
    local ptt_mode=cat f
    f=$(app_hfpacket_settings_file hf)
    assert_eq "$(app_hfpacket_command hf)" "$(printf '%s\n' python3 "$DXB_LIB/hfpacket_panel.py" "$f")"
    app_hfpacket_wire hf || _fail "HF wiring failed"
    assert_file_contains "$f" "MODEM 300"
    assert_file_contains "$f" "PTT RIG 2 127.0.0.1:4536"
    ptt_mode=none
    app_hfpacket_wire hf || _fail "receive-only HF wiring failed"
    assert_file_contains "$f" "ADEVICE plughw:CARD=HF,DEV=0 null"
    assert_file_not_contains "$f" "PTT RIG"
  )
}

test_apps_mercury_source_uses_a_scoped_key_and_limits_packages() {
  (
    source "$DXB_LIB/apps/mercury.sh"
    DXB_ETC_APT=$TEST_TMP/apt DXB_SHARE=$DXB_ROOT/provision/share
    mkdir -p "$DXB_ETC_APT"/{sources.list.d,preferences.d}
    app_mercury_prepare_source || _fail "Mercury source setup failed"
    app_mercury_prepare_source || _fail "Mercury source could not be reused"
    assert_file_contains "$DXB_ETC_APT/sources.list.d/dxberry-mercury.list" "signed-by=$DXB_SHARE/hermes-archive.asc"
    assert_file_contains "$DXB_ETC_APT/preferences.d/dxberry-mercury" "Package: mercury mercury-ui"
    assert_file_contains "$DXB_ETC_APT/preferences.d/dxberry-mercury" "Pin-Priority: -1"
  )
}

test_apps_varac_installs_the_native_local_kit() {
  fx_apps_env
  mkdir -p "$DXB_STATE_DIR/installers"
  python3 - "$DXB_STATE_DIR/installers/varac.zip" <<'PY'
from zipfile import ZipFile
import sys
with ZipFile(sys.argv[1], "w") as kit:
    kit.writestr("VarAC/README.txt", "VarAC 17.1.7 (Rust) - Linux test build")
    kit.writestr("VarAC/VarAC", bytes.fromhex("7f454c460201" + "00" * 12 + "b700"))
    for name in ("License.txt", "THIRD-PARTY-LICENSES.txt", "VarAC_cat_commands.ini",
                 "VarAC_templates.ini", "VarAC_UI_languages.ini"):
        kit.writestr("VarAC/" + name, "fixture")
PY
  dxb_apps_install varac > "$TEST_TMP/out" || _fail "could not install the operator kit"
  assert_eq "$(dxb_apps_version varac)" "17.1.7"
  [[ -x $DXB_APPS_OPT/varac/VarAC ]] || _fail "missing client"
  # An online publisher update goes through the normal download and version check.
  local profile=$TEST_TMP/home/dxbapps/varac/radio1
  mkdir -p "$profile"
  printf 'MyCall=N0CALL\n' > "$profile/VarAC.ini"
  printf 'saved contacts\n' > "$profile/VarAC.db"
  python3 - "$DXB_STATE_DIR/installers/varac.zip" "$TEST_TMP/http/vendor.zip" <<'PYKIT'
import sys
from zipfile import ZipFile
with ZipFile(sys.argv[1]) as old, ZipFile(sys.argv[2], "w") as new:
    for member in old.namelist():
        data = old.read(member)
        if member.endswith("README.txt"):
            data = data.replace(b"17.1.7", b"17.2.0")
        new.writestr(member, data)
PYKIT
  (
    DXB_APPS_CURL=publisher_fixture
    publisher_fixture() {
      if [[ " $* " == *" --head "* ]]; then echo 'https://example.org/VarAC_17.2.0_build_linux-arm64-raspberrypi.zip?download=1'
      else
        while [[ $# -gt 1 && $1 != -o ]]; do shift; done
        cp "$TEST_TMP/http/vendor.zip" "$2"
      fi
    }
    assert_ok dxb_apps_install varac update > "$TEST_TMP/out"
    assert_eq "$(dxb_apps_version varac)" "17.2.0"
    assert_file_contains "$profile/VarAC.ini" "MyCall=N0CALL"
    assert_file_contains "$profile/VarAC.db" "saved contacts"
    # Metadata changed while a ZIP was in flight: never replace the previous kit.
    cp "$DXB_STATE_DIR/installers/varac.zip" "$TEST_TMP/http/vendor.zip"
    echo 17.1.9 > "$DXB_APPS_OPT/varac/VERSION"
    dxb_apps_install varac update >/dev/null 2>&1; assert_eq "$?" "6"
    assert_eq "$(dxb_apps_version varac)" "17.1.9"
  )
  echo 'invalid kit' > "$DXB_STATE_DIR/installers/varac.zip"
  dxb_apps_install varac update >/dev/null 2>&1; assert_eq "$?" "6"
  assert_eq "$(dxb_apps_version varac)" "17.1.9"
}

test_apps_xara_prefers_the_bundled_varac_kit() {
  fx_apps_env
  mkdir -p "$DXB_STATE_DIR/installers" "$TEST_TMP/share"
  local DXB_SHARE=$TEST_TMP/share
  python3 - "$DXB_STATE_DIR/installers/xara.zip" "$DXB_SHARE/xara.zip" <<'PYKIT'
import sys
from zipfile import ZipFile
for file, version in zip(sys.argv[1:], ("0.1.3", "0.1.3+" + "d" * 40)):
    with ZipFile(file, "w") as kit:
        kit.writestr("xara", bytes.fromhex("7f454c460201" + "00" * 12 + "b700"))
        kit.writestr("LICENSE", "MIT")
        kit.writestr("VERSION", version + "\n")
PYKIT
  assert_eq "$(dxb_apps_source_latest local:xara | jq -r .version)" \
    "0.1.3+dddddddddddddddddddddddddddddddddddddddd"
  dxb_apps_install xara > "$TEST_TMP/out" || _fail "could not install bundled XARA"
  assert_eq "$(dxb_apps_version xara)" "0.1.3+dddddddddddddddddddddddddddddddddddddddd"
  local releases=$TEST_TMP/http/Dustpan95/xara
  mkdir -p "$releases"
  jq -n '[{draft:false, prerelease:false, assets:[{name:"xara-varac17-aarch64.zip",
    label:"0.1.4", digest:("sha256:"+("b"*64)), browser_download_url:"https://github.com/Dustpan95/xara/releases/download/v0.1.4/xara-varac17-aarch64.zip"}]}]' > "$releases/releases?per_page=100"
  assert_eq "$(dxb_apps_latest xara | jq -r .version)" "0.1.4"
  assert_eq "$(dxb_apps_latest xara | jq -r .type)" kit
  assert_ok dxb_apps_upgrade_available xara local:xara "0.1.3+dddddddddddddddddddddddddddddddddddddddd" "0.1.4" kit
  assert_fails dxb_apps_upgrade_available xara local:xara "0.1.4" "0.1.3" local

}

test_apps_xara_trial_uses_receive_audio_and_discards_playback() {
  fx_apps_env
  mkdir -p "$DXB_STATE_DIR/installers"
  python3 - "$DXB_STATE_DIR/installers/xara.zip" <<'PY'
from zipfile import ZipFile
import sys
with ZipFile(sys.argv[1], "w") as kit:
    kit.writestr("xara", bytes.fromhex("7f454c460201" + "00" * 12 + "b700"))
    kit.writestr("LICENSE", "fixture")
    kit.writestr("VERSION", "0.1.3\n")
PY
  dxb_apps_install xara > "$TEST_TMP/out" || _fail "could not install the native XARA kit"
  assert_eq "$(dxb_apps_version xara)" "0.1.3"
  [[ -x $DXB_APPS_OPT/xara/xara ]] || _fail "missing native modem"
  (
    source "$DXB_LIB/apps/xara.sh"
    dxb_apps_station() { echo '{"call":"N0CALL"}'; }
    app_xara_firstfill ft991 || _fail "could not prepare station callsign"
    assert_eq "$(app_xara_command ft991 | tail -n +10 | paste -sd ' ')" \
      "PULSE_SOURCE=FT991.in $DXB_APPS_OPT/xara/xara --call N0CALL --hf 500 --audio alsa --capture pulse --playback null --addr 127.0.0.1 --port 8300 --kiss-port 8100"
  )
}

test_apps_mercury_modem_only_update() (
  fx_apps_env
  AP_INSTALLED="mercury-ui=2.0 mercury=1.9"
  AP_CANDIDATE=2.0
  assert_eq "$(dxb_update_apps_info true | jq -c '[.mercury.update,has("mercurygw")]')" '[true,false]'
  assert_contains "$(dxb_apps_in_use mercurygw)" "Mercury HF also uses the modem"
  local DXB_ETC_APT=$TEST_TMP/etc/apt DXB_SHARE=$DXB_ROOT/provision/share
  mkdir -p "$DXB_ETC_APT/preferences.d" "$DXB_ETC_APT/sources.list.d"
  assert_ok dxb_apps_install mercury update >/dev/null
  assert_file_contains "$TEST_TMP/calls" "--only-upgrade mercury-ui mercury"
)

test_apps_mercury_gateway_standalone_modem_install_and_update() (
  fx_apps_env
  local DXB_ETC_APT=$TEST_TMP/etc/apt DXB_SHARE=$DXB_ROOT/provision/share
  mkdir -p "$DXB_ETC_APT/preferences.d" "$DXB_ETC_APT/sources.list.d"
  assert_ok dxb_apps_install mercurygw > /dev/null
  assert_file_contains "$TEST_TMP/calls" "--no-upgrade pulseaudio pulseaudio-utils socat python3 python3-websockets mercury"
  assert_file_not_contains "$TEST_TMP/calls" "mercury-ui"
  assert_file_not_contains "$TEST_TMP/calls" "tigervnc"
  AP_INSTALLED="mercury=1.9" AP_CANDIDATE=2.0
  assert_eq "$(dxb_apps_version mercurygw)" "1.9"
  assert_eq "$(dxb_update_apps_info true | jq -c '[.mercurygw.update,has("mercury")]')" '[true,false]'
  DXB_RADIOS=$(jq -c '.radios.radio1.owner="mercurygw"' <<< "$DXB_RADIOS")
  assert_contains "$(dxb_apps_in_use mercury)" "radio1"
  assert_contains "$(dxb_apps_in_use mercurygw)" "radio1"
)

test_wsjtz_feed_selects_current_arm64_package_with_digest() (
  fx_apps_env
  local dir=$TEST_TMP/http/Dustpan95/DXBerry-Pi/releases/tags
  mkdir -p "$dir"
  jq -n --arg hex "$(printf 'a%.0s' {1..64})" '{tag_name:"wsjtz-packages", assets:
    (["wsjtz_2.0.9+dxb3_arm64.deb","wsjtz_2.0.21+dxb10_arm64.deb","wsjtz_2.0.21+dxb2_arm64.deb","wsjtz_9.0.0+dxb1_amd64.deb"] |
    map({name:., state:"uploaded",browser_download_url:("https://dl/"+.),digest:("sha256:"+$hex)}))}' > "$dir/wsjtz-packages"
  assert_eq "$(dxb_apps_latest wsjtz | jq -r .version)" "2.0.21+dxb10"
  jq '(.assets[] | select(.name == "wsjtz_2.0.21+dxb10_arm64.deb")).digest = null' "$dir/wsjtz-packages" > "$dir/bad"
  mv "$dir/bad" "$dir/wsjtz-packages"
  assert_fails dxb_apps_latest wsjtz
)

test_modem_inventory_uses_engines_independently_of_clients() (
  fx_apps_env
  export -f ap_dpkgq
  mkdir -p "$DXB_APPS_OPT/ardop" "$DXB_APPS_OPT/xara"
  echo 1.1 > "$DXB_APPS_OPT/ardop/VERSION"
  touch "$DXB_APPS_OPT/ardop/ardopcf"
  chmod +x "$DXB_APPS_OPT/ardop/ardopcf"
  mkdir -p "$DXB_APPS_OPT/meshardop"
  echo 2.0 > "$DXB_APPS_OPT/meshardop/VERSION"
  echo 9 > "$DXB_APPS_OPT/xara/VERSION"
  local info
  info=$(AP_INSTALLED='pat mercury-ui direwolf=1.7' DXB_FAKE_EUID=0 "$DXB_ROOT/provision/bin/dxberry-app" modems --json) || { _fail "could not read engine inventory"; return; }
  assert_eq "$(jq -r '.[]|select(.id=="mercury")|.installed' <<< "$info")" false
  assert_eq "$(jq -r '.[]|select(.id=="ardop")|[.installed,.version]|@tsv' <<< "$info")" $'true\t1.1'
  assert_eq "$(jq -r '.[]|select(.id=="meshardop")|.installed' <<< "$info")" false
  rm "$DXB_APPS_OPT/ardop/ardopcf"
  touch "$DXB_APPS_OPT/meshardop/ardopcf"
  chmod +x "$DXB_APPS_OPT/meshardop/ardopcf"
  info=$(AP_INSTALLED='pat mercury-ui direwolf=1.7' DXB_FAKE_EUID=0 "$DXB_ROOT/provision/bin/dxberry-app" modems --json) || return 1
  assert_eq "$(jq -r '.[]|select(.id=="ardop")|.installed' <<< "$info")" false
  assert_eq "$(jq -r '.[]|select(.id=="meshardop")|[.installed,.version]|@tsv' <<< "$info")" $'true\t2.0'
  assert_eq "$(jq -r '.[]|select(.id=="xara")|.installed' <<< "$info")" false
  assert_eq "$(jq -r '.[]|select(.id=="packet")|.version' <<< "$info")" 1.7
  assert_not_contains "$(cat "$TEST_TMP/calls")" "systemctl start"
)
