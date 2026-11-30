#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2034,SC2317
source "$DXB_LIB/common.sh"
source "$DXB_LIB/config.sh"
source "$DXB_LIB/graywolf.sh"
source "$DXB_LIB/settings.sh"
source "$DXB_LIB/update.sh"
source "$DXB_LIB/gps.sh"
source "$DXB_LIB/radio.sh"
source "$DXB_LIB/apps.sh"
source "$DXB_ROOT/tests/fixtures/apps.sh"

# up_env: a Pi on DXBerry 0.3.0-rc3 with Graywolf 0.14.13; GitHub, Graywolf's releases and apt
# answer from files under $TEST_TMP (nothing reaches the network).
up_env() {
  # a stub path from a deleted temp dir must never leak from one test into the next (both are
  # exported into this shared shell by up_provision_stub, below)
  unset DXB_UPDATE_PROVISION DXB_PROVISION_LOG
  # up_apps_env's systemctl stand-in must not outlive its test
  unset -f systemctl
  # no update test reaches the real systemctl: a recorder in $TEST_TMP/calls (up_sc, below)
  export DXB_SYSTEMCTL=up_sc
  export DXB_DIETPI_DIR=$TEST_TMP/dietpi DXB_STATE_DIR=$TEST_TMP/state DXB_LOG_FILE=$TEST_TMP/state/log DXB_RUN_DIR=$TEST_TMP/run \
    DXB_SYSTEMD_DIR=$TEST_TMP/systemd DXB_UPDATE_RADIO_RULES_FILE=$TEST_TMP/etc/70-radio.rules \
    DXB_UPDATE_CACHE=$TEST_TMP/state/update-check.json DXB_UPDATE_CONF=$TEST_TMP/state/update.conf \
    DXB_UPDATE_JOB_FILE=$TEST_TMP/run/update-job.json DXB_UPDATE_RESULT=$TEST_TMP/run/update-result.json \
    DXB_UPDATE_WORK=$TEST_TMP/state/update-work DXB_OPT=$TEST_TMP/opt/dxberry DXB_SBIN=$TEST_TMP/sbin \
    DXB_RELEASE_FILE=$TEST_TMP/etc/dxberry-release DXB_REBOOT_FLAG=$TEST_TMP/run/reboot-required \
    DXB_UPDATE_CURL=up_curl DXB_CURL=up_curl DXB_APT_GET=up_apt DXB_DPKG_CMD=up_dpkg_cmd DXB_GW_RELEASES=http://gw-rel DXB_DPKG_ARCH=arm64 \
    DXB_UPDATE_API=http://api/releases DXB_BOOT_DIR=$TEST_TMP/boot DXB_ZONEINFO_DIR=$TEST_TMP/nozone
  mkdir -p "$DXB_STATE_DIR" "$DXB_RUN_DIR" "$TEST_TMP/etc" "$TEST_TMP/http" "$DXB_SBIN" "$DXB_BOOT_DIR"
  printf 'DXBERRY_VERSION=0.3.0-rc3\nDXBERRY_COMMIT=abc1234\nDXBERRY_BUILD_DATE=2026-10-06T00:00:00Z\n' > "$DXB_RELEASE_FILE"
  printf 'PASSWORD=<applied>\n' > "$DXB_BOOT_DIR/dxberry.txt"
  printf 'aaaa  graywolf_0.14.14_arm64.deb\nbbbb  graywolf_0.14.14_amd64.deb\n' > "$TEST_TMP/http/checksums.txt"
  # newest first, as GitHub lists them: an rc with an update file, an rc without, a full release without
  jq -n '[
    {tag_name: "v0.3.0-rc4", prerelease: true, draft: false, assets: [
      {name: "DXBerry-Pi-0.3.0-rc4-rpi234-arm64.img.xz", browser_download_url: "http://files/DXBerry-Pi-0.3.0-rc4-rpi234-arm64.img.xz"},
      {name: "dxberry-pi-0.3.0-rc4.tar.gz", browser_download_url: "http://files/dxberry-pi-0.3.0-rc4.tar.gz"},
      {name: "dxberry-pi-0.3.0-rc4.tar.gz.sha256", browser_download_url: "http://files/dxberry-pi-0.3.0-rc4.tar.gz.sha256"}]},
    {tag_name: "v0.3.0-rc3", prerelease: true, draft: false, assets: [
      {name: "DXBerry-Pi-0.3.0-rc3-rpi234-arm64.img.xz", browser_download_url: "http://files/x.img.xz"}]},
    {tag_name: "v0.2.1", prerelease: false, draft: false, assets: [
      {name: "DXBerry-Pi-0.2.1-rpi234-arm64.img.xz", browser_download_url: "http://files/y.img.xz"}]}
  ]' > "$TEST_TMP/http/releases.json"
  printf 'Inst libfoo1 [1.0] (1.1 Debian:13/stable [arm64])\nInst bar [2] (3 Debian:13/stable [all])\nConf libfoo1 (1.1)\n' > "$TEST_TMP/apt-sim"
  : > "$TEST_TMP/calls"
}
# up_curl ARGS...: curl for the tests - the URL's last path part is a file under $TEST_TMP/http
# (the releases API answers from releases.json); -o FILE writes it there; a missing file is curl's 22.
up_curl() {
  local url='' out='' f
  while (( $# )); do case $1 in -o) out=$2; shift ;; http*) url=$1 ;; esac; shift; done
  echo "curl $url" >> "$TEST_TMP/calls"
  if [[ $url == "$DXB_UPDATE_API" ]]; then f=$TEST_TMP/http/releases.json; else f=$TEST_TMP/http/${url##*/}; fi
  [[ -f $f ]] || return 22
  if [[ -n $out ]]; then cp "$f" "$out"; else cat "$f"; fi
}
# up_apt ARGS...: apt-get for the tests - records the call; -s prints $TEST_TMP/apt-sim. Exits
# with $TEST_TMP/apt-rc (0) - or, when $TEST_TMP/apt-fail-on holds one of this call's own words
# (e.g. "update" or "upgrade"), only THAT subcommand fails, so a test can fail just one of them.
up_apt() {
  echo "apt-get $*" >> "$TEST_TMP/calls"
  if [[ " $* " == *" -s "* ]]; then cat "$TEST_TMP/apt-sim"; fi
  local fail w
  fail=$(cat "$TEST_TMP/apt-fail-on" 2> /dev/null || true)
  if [[ -n $fail ]]; then
    for w in "$@"; do [[ $w == "$fail" ]] && return "$(cat "$TEST_TMP/apt-rc" 2> /dev/null || echo 100)"; done
    return 0
  fi
  return "$(cat "$TEST_TMP/apt-rc" 2> /dev/null || echo 0)"
}
# up_dpkg_cmd ARGS...: dpkg --configure -a for the tests - records the call, offline, 0 unless
# $TEST_TMP/dpkg-rc says otherwise.
up_dpkg_cmd() {
  echo "dpkg $*" >> "$TEST_TMP/calls"
  return "$(cat "$TEST_TMP/dpkg-rc" 2> /dev/null || echo 0)"
}
up_cfg() { dxb_config_load "$DXB_BOOT_DIR/dxberry.txt" > /dev/null 2>&1; dxb_config_validate > /dev/null 2>&1; }

test_update_newer_orders_release_candidates_before_their_release() {
  assert_ok dxb_update_newer 0.3.0-rc3 0.3.0-rc4
  assert_ok dxb_update_newer 0.3.0-rc4 0.3.0
  assert_ok dxb_update_newer v0.2.1 0.3.0-rc1
  assert_fails dxb_update_newer 0.3.0 0.3.0-rc4
  assert_fails dxb_update_newer 0.3.0 0.3.0
  assert_fails dxb_update_newer 0.3.0 ''
  assert_ok dxb_update_newer '' 0.3.0
}

test_update_prereleases_setting() {
  up_env
  assert_eq "$(dxb_update_prereleases)" "off"
  assert_ok dxb_update_set_prereleases on
  assert_eq "$(dxb_update_prereleases)" "on"
  dxb_update_set_prereleases maybe; assert_eq "$?" "2"
  assert_eq "$(dxb_update_prereleases)" "on"
}

test_update_dxberry_info_offers_only_releases_with_an_update_file() {
  local j
  up_env
  j=$(dxb_update_dxberry_info)
  # pre-releases off: the only full release (0.2.1) has no update file
  assert_eq "$(jq -c '{installed, latest, update, include_prereleases}' <<< "$j")" '{"installed":"0.3.0-rc3","latest":null,"update":false,"include_prereleases":false}'
  dxb_update_set_prereleases on
  j=$(dxb_update_dxberry_info)
  assert_eq "$(jq -c '{latest, prerelease, update, name}' <<< "$j")" '{"latest":"0.3.0-rc4","prerelease":true,"update":true,"name":"dxberry-pi-0.3.0-rc4.tar.gz"}'
  assert_eq "$(jq -r '.sha_url' <<< "$j")" "http://files/dxberry-pi-0.3.0-rc4.tar.gz.sha256"
  # the newest is what is installed: nothing to do
  sed -i 's/0.3.0-rc3/0.3.0-rc4/' "$DXB_RELEASE_FILE"
  assert_eq "$(dxb_update_dxberry_info | jq -r '.update')" "false"
  rm "$TEST_TMP/http/releases.json"
  dxb_update_dxberry_info > /dev/null 2>&1; assert_eq "$?" "1"
}

# What is installed is the tree in $DXB_OPT: its VERSION, not /etc/dxberry-release (a release file
# that did not take after a swap must not offer the same update again). The release file still
# gives the commit, and the version only when VERSION cannot be read.
test_update_dxberry_info_reads_the_installed_version_from_the_tree() {
  local j
  up_env
  up_tree "$DXB_OPT" 0.3.0-rc4
  dxb_update_set_prereleases on
  j=$(dxb_update_dxberry_info)
  assert_eq "$(jq -c '{installed, commit, latest, update}' <<< "$j")" '{"installed":"0.3.0-rc4","commit":"abc1234","latest":"0.3.0-rc4","update":false}'
  rm "$DXB_OPT/VERSION"
  assert_eq "$(dxb_update_dxberry_info | jq -c '{installed, update}')" '{"installed":"0.3.0-rc3","update":true}'
}

# The pre-release switch shows the real setting even when the release list could not be read.
test_update_check_keeps_the_prerelease_setting_when_dxberry_fails() {
  local j
  up_env
  dxb_update_set_prereleases on
  rm "$TEST_TMP/http/releases.json"
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; dxb_update_check refresh )
  assert_contains "$(jq -r '.dxberry.error' <<< "$j")" "DXBerry"
  assert_eq "$(jq -r '.dxberry.include_prereleases' <<< "$j")" "true"
  dxb_update_set_prereleases off
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; dxb_update_check refresh )
  assert_eq "$(jq -r '.dxberry.include_prereleases' <<< "$j")" "false"
}

# A release created later but numbered lower (a back-port, a re-tag) must not win just because
# GitHub lists it first: the highest version among the candidates is "latest", not .[0] of the
# listing order (creation date).
test_update_dxberry_info_picks_the_highest_version_not_the_listing_order() {
  local j
  up_env
  jq -n '[
    {tag_name: "v0.3.0-rc2", prerelease: true, draft: false, assets: [
      {name: "dxberry-pi-0.3.0-rc2.tar.gz", browser_download_url: "http://files/dxberry-pi-0.3.0-rc2.tar.gz"},
      {name: "dxberry-pi-0.3.0-rc2.tar.gz.sha256", browser_download_url: "http://files/dxberry-pi-0.3.0-rc2.tar.gz.sha256"}]},
    {tag_name: "v0.3.0-rc4", prerelease: true, draft: false, assets: [
      {name: "dxberry-pi-0.3.0-rc4.tar.gz", browser_download_url: "http://files/dxberry-pi-0.3.0-rc4.tar.gz"},
      {name: "dxberry-pi-0.3.0-rc4.tar.gz.sha256", browser_download_url: "http://files/dxberry-pi-0.3.0-rc4.tar.gz.sha256"}]}
  ]' > "$TEST_TMP/http/releases.json"
  dxb_update_set_prereleases on
  j=$(dxb_update_dxberry_info)
  assert_eq "$(jq -r '.latest' <<< "$j")" "0.3.0-rc4"
  assert_eq "$(jq -r '.name' <<< "$j")" "dxberry-pi-0.3.0-rc4.tar.gz"
}

# An asset name becomes a download path ("$dl/$name"); the filter must reject anything but
# dxberry-pi-<version>.tar.gz - a crafted release asset with a slash in its name (path traversal)
# must never become a candidate.
test_update_dxberry_info_rejects_asset_names_with_unsafe_characters() {
  local j
  up_env
  jq -n '[
    {tag_name: "v0.3.0-rc9", prerelease: true, draft: false, assets: [
      {name: "dxberry-pi-../../../etc/cron.d/evil.tar.gz", browser_download_url: "http://files/evil.tar.gz"},
      {name: "dxberry-pi-../../../etc/cron.d/evil.tar.gz.sha256", browser_download_url: "http://files/evil.tar.gz.sha256"}]}
  ]' > "$TEST_TMP/http/releases.json"
  dxb_update_set_prereleases on
  j=$(dxb_update_dxberry_info)
  assert_eq "$(jq -r '.latest' <<< "$j")" "null"
}

test_update_graywolf_info_reports_latest_and_the_pin() {
  local j
  up_env
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; up_cfg; dxb_update_graywolf_info )
  assert_eq "$j" '{"installed":"0.14.13","latest":"0.14.14","pinned":null,"update":true}'
  printf 'PASSWORD=<applied>\nGRAYWOLF_VERSION=v0.14.13\n' > "$DXB_BOOT_DIR/dxberry.txt"
  printf 'aaaa  graywolf_0.14.13_arm64.deb\n' > "$TEST_TMP/http/checksums.txt"
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; up_cfg; dxb_update_graywolf_info )
  assert_eq "$(jq -c '{pinned, update}' <<< "$j")" '{"pinned":"v0.14.13","update":false}'
  assert_contains "$(cat "$TEST_TMP/calls")" "curl http://gw-rel/download/v0.14.13/checksums.txt"
}

test_update_system_info_counts_the_upgrades() {
  up_env
  assert_eq "$(dxb_update_system_info)" '{"count":2,"packages":["libfoo1","bar"]}'
  assert_contains "$(cat "$TEST_TMP/calls")" "apt-get update"
}

test_update_check_caches_and_keeps_the_live_parts_live() {
  local j
  up_env
  dxb_update_set_prereleases on
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; dxb_update_check )
  assert_eq "$(jq -r '.cached, .graywolf.update, .dxberry.update, .system.count, .reboot_required' <<< "$j" | tr '\n' ' ')" "false true true 2 false "
  assert_eq "$(jq -r 'has("cached") or has("reboot_required") or has("rollback")' "$DXB_UPDATE_CACHE")" "false"
  : > "$TEST_TMP/calls"; touch "$DXB_REBOOT_FLAG"
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; dxb_update_check )
  assert_eq "$(jq -r '.cached, .reboot_required' <<< "$j" | tr '\n' ' ')" "true true "
  assert_eq "$(cat "$TEST_TMP/calls")" ""
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; dxb_update_check refresh )
  assert_eq "$(jq -r '.cached' <<< "$j")" "false"
  # an old cache is refreshed
  jq '.checked_at = 1' "$DXB_UPDATE_CACHE" > "$DXB_UPDATE_CACHE.n" && mv "$DXB_UPDATE_CACHE.n" "$DXB_UPDATE_CACHE"
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; dxb_update_check )
  assert_eq "$(jq -r '.cached' <<< "$j")" "false"
  # a part that cannot be read says so; the rest still answers
  rm "$TEST_TMP/http/checksums.txt"
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; dxb_update_check refresh )
  assert_contains "$(jq -r '.graywolf.error' <<< "$j")" "Graywolf"
  assert_eq "$(jq -r '.dxberry.update' <<< "$j")" "true"
}

# An answer in which a part could not be read (offline, GitHub down) is kept only for
# DXB_UPDATE_ERROR_TTL_S (15 minutes), not the six hours of a good one: an offline Pi asks again soon.
test_update_check_keeps_a_failed_answer_only_briefly() {
  local j now
  up_env
  now=$(date +%s)
  jq -cn --argjson t "$(( now - 1000 ))" '{version:3, checked_at: $t, graywolf: {error: "x"}, dxberry: {update: false}, system: {count: 0}}' > "$DXB_UPDATE_CACHE"
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; dxb_update_check )
  assert_eq "$(jq -r '.cached, .graywolf.latest' <<< "$j" | tr '\n' ' ')" "false 0.14.14 "
  # younger than 15 minutes: still the cached answer
  jq -cn --argjson t "$(( now - 100 ))" '{version:3, checked_at: $t, graywolf: {installed: "0.14.13"}, dxberry: {error: "y"}, system: {count: 0}}' > "$DXB_UPDATE_CACHE"
  : > "$TEST_TMP/calls"
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; dxb_update_check )
  assert_eq "$(jq -r '.cached' <<< "$j")" "true"
  assert_eq "$(cat "$TEST_TMP/calls")" ""
  # an answer without an error keeps its six hours
  jq -cn --argjson t "$(( now - 1000 ))" '{version:3, checked_at: $t, graywolf: {installed: "0.14.13"}, dxberry: {update: false}, system: {count: 0}}' > "$DXB_UPDATE_CACHE"
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; dxb_update_check )
  assert_eq "$(jq -r '.cached' <<< "$j")" "true"
  jq -cn --argjson t "$(( now - 1000 ))" '{version:3, checked_at: $t, graywolf: {installed: "0.14.13"}, dxberry: {update: false}, system: {error: "z"}}' > "$DXB_UPDATE_CACHE"
  j=$( dpkg-query() { printf 'installed 0.14.13\n'; }; dxb_update_check )
  assert_eq "$(jq -r '.cached, .system.count' <<< "$j" | tr '\n' ' ')" "false 2 "
}

# A check that overlaps an update job must not cache what it read: the job drops the cache when it
# finishes, and a check that started before that would put the old versions back for six hours.
# Not written while a job runs, nor when the last job finished at or after the check began.
# up_check_to_file: dxb_update_check into $TEST_TMP/check.json, Graywolf 0.14.13 installed and
# systemctl is-active answering from $TEST_TMP/active (one unit per line).
up_check_to_file() {
  (
    # shellcheck disable=SC2317  # invoked indirectly by dxb_update_check
    dpkg-query() { printf 'installed 0.14.13\n'; }
    # shellcheck disable=SC2317
    systemctl() { case $1 in is-active) grep -qx "${*: -1}" "$TEST_TMP/active" ;; *) return 0 ;; esac; }
    dxb_update_check > "$TEST_TMP/check.json"
  )
}
test_update_check_never_caches_across_a_job() {
  local now
  up_env
  now=$(date +%s)
  : > "$TEST_TMP/active"
  # a job is running
  printf '{"unit":"dxberry-job-update-system-1","kind":"system","started":1}\n' > "$DXB_UPDATE_JOB_FILE"
  echo dxberry-job-update-system-1 > "$TEST_TMP/active"
  up_check_to_file
  assert_eq "$(jq -r '.cached, .system.count' "$TEST_TMP/check.json" | tr '\n' ' ')" "false 2 "
  [[ -e $DXB_UPDATE_CACHE ]] && _fail "a check made while an update job runs must not be cached"
  # the job finished while the check ran (its result is no older than the check)
  : > "$TEST_TMP/active"
  jq -cn --argjson t "$(( now + 5 ))" '{exit: 0, finished: $t}' > "$DXB_UPDATE_RESULT"
  up_check_to_file
  [[ -e $DXB_UPDATE_CACHE ]] && _fail "a check that overlapped a job's end must not be cached"
  # the job finished long before: cached as usual
  jq -cn '{exit: 0, finished: 1}' > "$DXB_UPDATE_RESULT"
  up_check_to_file
  [[ -e $DXB_UPDATE_CACHE ]] || _fail "a check after the job finished is cached"
}

test_update_rollback_info() {
  up_env
  assert_eq "$(dxb_update_rollback_info)" '{"available":false,"version":null,"updates":false}'
  mkdir -p "$DXB_OPT.prev/bin"; echo 0.3.0-rc2 > "$DXB_OPT.prev/VERSION"; : > "$DXB_OPT.prev/bin/dxberry-provision"; chmod +x "$DXB_OPT.prev/bin/dxberry-provision"
  # half-deleted (no lib/common.sh yet): never offered, even with a provisioner and a VERSION
  assert_eq "$(dxb_update_rollback_info)" '{"available":false,"version":null,"updates":false}'
  mkdir -p "$DXB_OPT.prev/lib"; : > "$DXB_OPT.prev/lib/common.sh"
  assert_eq "$(dxb_update_rollback_info)" '{"available":true,"version":"0.3.0-rc2","updates":false}'
  : > "$DXB_OPT.prev/bin/dxberry-update"
  assert_eq "$(dxb_update_rollback_info)" '{"available":true,"version":"0.3.0-rc2","updates":true}'
}

# up_tree DIR VERSION: an installed DXBerry tree (the repo's provision/) at DIR claiming VERSION.
up_tree() {
  mkdir -p "$1" && cp -r "$DXB_ROOT/provision/." "$1/" && echo "$2" > "$1/VERSION"
  # Historical update fixtures model releases from before native collection.
  # Dedicated release tests explicitly add the capability when modelling it.
  rm -f "$1/share/wsjtx-native-protocol"
}
# up_provision_stub: an EXECUTABLE stand-in for the new tree's dxberry-provision recording how it ran.
up_provision_stub() {
  # shellcheck disable=SC2016  # single-quoted on purpose: expands when the generated stub script runs, not here
  printf '#!/bin/bash\necho "LIB=$DXB_LIB LOG=$DXB_LOG_FILE UPGRADE=$DXB_GW_UPGRADE TTY=$DXB_TTY UMASK=$(umask)" >> %q\nexit "$(cat %q 2> /dev/null || echo 0)"\n' \
    "$TEST_TMP/provision-ran" "$TEST_TMP/provision-rc" > "$TEST_TMP/provision-stub"
  chmod +x "$TEST_TMP/provision-stub"
  export DXB_UPDATE_PROVISION=$TEST_TMP/provision-stub DXB_PROVISION_LOG=$TEST_TMP/state/provision.log
}
# up_release_file VERSION [native]: build the update file and serve it. Historical
# fixtures predate native collection; new capability cases opt in explicitly.
up_release_file() {
  "$DXB_ROOT/build/make-update-tarball.sh" "$1" "$TEST_TMP/http" > /dev/null || { _fail "could not build the update file"; return; }
  [[ ${2:-} == native ]] && return 0
  local name=dxberry-pi-$1.tar.gz stage=$TEST_TMP/legacy-release-fixture
  mkdir -p "$stage"
  tar -xzf "$TEST_TMP/http/$name" -C "$stage" --no-same-owner
  rm -f "$stage/dxberry/share/wsjtx-native-protocol"
  tar --owner=0 --group=0 --numeric-owner -czf "$TEST_TMP/http/$name" -C "$stage" dxberry
  ( cd "$TEST_TMP/http" && sha256sum "$name" > "$name.sha256" )
  rm -rf "$stage"
}

test_update_apply_dxberry_swaps_the_tree_and_runs_the_new_setup() {
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc3
  dxb_update_set_prereleases on
  up_release_file 0.3.0-rc4
  : > "$TEST_TMP/calls"
  local profile=$TEST_TMP/var/lib/dxberry-apps
  local -x DXB_APPS_HOME=$profile
  mkdir -p "$profile/.config" "$profile/.local/share/WSJT-X"
  echo 'custom audio and logging' > "$profile/.config/WSJT-X.ini"
  echo 'logged contact' > "$profile/.local/share/WSJT-X/wsjtx_log.adi"
  sha256sum "$profile/.config/WSJT-X.ini" "$profile/.local/share/WSJT-X/wsjtx_log.adi" "$DXB_BOOT_DIR/dxberry.txt" > "$TEST_TMP/preserved"
  assert_ok dxb_update_apply_dxberry > "$TEST_TMP/out" 2>&1
  assert_ok sha256sum --check --status "$TEST_TMP/preserved"
  # no program session is listed: nothing restarts
  assert_not_contains "$(cat "$TEST_TMP/calls")" "restart"
  assert_eq "$(cat "$DXB_OPT/VERSION")" "0.3.0-rc4"
  assert_eq "$(cat "$DXB_OPT.prev/VERSION")" "0.3.0-rc3"
  assert_file_contains "$DXB_RELEASE_FILE" "DXBERRY_VERSION=0.3.0-rc4"
  [[ -L $DXB_SBIN/dxberry-config && -L $DXB_SBIN/dxberry-status ]] || _fail "the commands must be linked"
  [[ -e $DXB_SBIN/dxberry-preboot ]] && _fail "dxberry-preboot is never linked"
  assert_eq "$(cat "$TEST_TMP/provision-ran")" "LIB=$DXB_OPT/lib LOG=$TEST_TMP/state/provision.log UPGRADE=0 TTY=/dev/null UMASK=0022"
  [[ -d $DXB_OPT.new || -d $DXB_OPT.old ]] && _fail "no staging tree must be left behind"
  [[ -e $DXB_UPDATE_WORK/download ]] && _fail "the download directory must be removed after a successful update"
  # nothing newer: nothing to do
  : > "$TEST_TMP/provision-ran"
  assert_ok dxb_update_apply_dxberry > /dev/null 2>&1
  assert_eq "$(cat "$TEST_TMP/provision-ran")" ""
}

test_update_apply_dxberry_changes_nothing_on_a_bad_download() {
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc3
  dxb_update_set_prereleases on
  up_release_file 0.3.0-rc4
  echo "0000000000000000000000000000000000000000000000000000000000000000  dxberry-pi-0.3.0-rc4.tar.gz" > "$TEST_TMP/http/dxberry-pi-0.3.0-rc4.tar.gz.sha256"
  dxb_update_apply_dxberry > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_contains "$(cat "$TEST_TMP/out")" "checksum"
  assert_eq "$(cat "$DXB_OPT/VERSION")" "0.3.0-rc3"
  [[ -e $DXB_OPT.prev || -e $DXB_OPT.new || -e $DXB_OPT.old ]] && _fail "a refused update leaves no other tree"
  [[ -e $DXB_UPDATE_WORK/download ]] && _fail "the download directory must be removed after a refused update"
  # an archive without a provisioner is refused too
  mkdir -p "$TEST_TMP/bad/dxberry"; echo 0.3.0-rc4 > "$TEST_TMP/bad/dxberry/VERSION"
  tar -czf "$TEST_TMP/http/dxberry-pi-0.3.0-rc4.tar.gz" -C "$TEST_TMP/bad" dxberry
  ( cd "$TEST_TMP/http" && sha256sum dxberry-pi-0.3.0-rc4.tar.gz > dxberry-pi-0.3.0-rc4.tar.gz.sha256 )
  dxb_update_apply_dxberry > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_eq "$(cat "$DXB_OPT/VERSION")" "0.3.0-rc3"
  assert_eq "$(cat "$TEST_TMP/provision-ran" 2> /dev/null)" ""
  # an archive with a provisioner and a VERSION but no lib/common.sh is refused too - a tree
  # without it would later be refused for rollback anyway (dxb_update_rollback_info)
  rm -rf "$TEST_TMP/bad"; mkdir -p "$TEST_TMP/bad/dxberry/bin"
  : > "$TEST_TMP/bad/dxberry/bin/dxberry-provision"; chmod +x "$TEST_TMP/bad/dxberry/bin/dxberry-provision"
  echo 0.3.0-rc4 > "$TEST_TMP/bad/dxberry/VERSION"
  tar -czf "$TEST_TMP/http/dxberry-pi-0.3.0-rc4.tar.gz" -C "$TEST_TMP/bad" dxberry
  ( cd "$TEST_TMP/http" && sha256sum dxberry-pi-0.3.0-rc4.tar.gz > dxberry-pi-0.3.0-rc4.tar.gz.sha256 )
  dxb_update_apply_dxberry > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_eq "$(cat "$DXB_OPT/VERSION")" "0.3.0-rc3"
  assert_eq "$(cat "$TEST_TMP/provision-ran" 2> /dev/null)" ""
}

# The archive's own VERSION must agree with the release metadata ("latest") that picked it: a
# crafted or corrupted archive whose internal VERSION disagrees is refused, nothing changed.
test_update_apply_dxberry_refuses_a_version_mismatch() {
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc3
  dxb_update_set_prereleases on
  up_release_file 0.3.0-rc4
  mkdir -p "$TEST_TMP/tamper"
  tar -xzf "$TEST_TMP/http/dxberry-pi-0.3.0-rc4.tar.gz" -C "$TEST_TMP/tamper"
  echo "0.3.0-rc9" > "$TEST_TMP/tamper/dxberry/VERSION"
  tar -czf "$TEST_TMP/http/dxberry-pi-0.3.0-rc4.tar.gz" -C "$TEST_TMP/tamper" dxberry
  ( cd "$TEST_TMP/http" && sha256sum dxberry-pi-0.3.0-rc4.tar.gz > dxberry-pi-0.3.0-rc4.tar.gz.sha256 )
  dxb_update_apply_dxberry > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_contains "$(cat "$TEST_TMP/out")" "VERSION"
  assert_eq "$(cat "$DXB_OPT/VERSION")" "0.3.0-rc3"
  [[ -e $DXB_OPT.prev || -e $DXB_OPT.new || -e $DXB_OPT.old ]] && _fail "a refused update leaves no other tree"
}

# An archive member that climbs out of the tree (dxberry/../../x) is refused, nothing changed, and
# nothing is written outside the staging tree.
test_update_apply_dxberry_refuses_an_archive_member_outside_the_tree() {
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc3
  dxb_update_set_prereleases on
  up_release_file 0.3.0-rc4
  mkdir -p "$TEST_TMP/evil"
  tar -xzf "$TEST_TMP/http/dxberry-pi-0.3.0-rc4.tar.gz" -C "$TEST_TMP/evil"
  echo escaped > "$TEST_TMP/evil/payload"
  tar -czf "$TEST_TMP/http/dxberry-pi-0.3.0-rc4.tar.gz" -C "$TEST_TMP/evil" --transform='s,^payload$,dxberry/../../payload,' dxberry payload
  ( cd "$TEST_TMP/http" && sha256sum dxberry-pi-0.3.0-rc4.tar.gz > dxberry-pi-0.3.0-rc4.tar.gz.sha256 )
  tar -tzf "$TEST_TMP/http/dxberry-pi-0.3.0-rc4.tar.gz" 2> /dev/null | grep -qx 'dxberry/../../payload' || _fail "the crafted archive lacks its ../ member"
  dxb_update_apply_dxberry > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_contains "$(cat "$TEST_TMP/out")" "nothing changed"
  assert_eq "$(cat "$DXB_OPT/VERSION")" "0.3.0-rc3"
  [[ -e $DXB_OPT.prev || -e $DXB_OPT.new || -e $DXB_OPT.old ]] && _fail "a refused update leaves no other tree"
  assert_eq "$(find "$TEST_TMP" -name payload ! -path "$TEST_TMP/evil/*")" ""
  assert_eq "$(cat "$TEST_TMP/provision-ran" 2> /dev/null)" ""
}

# A failed second rename (the new tree into place, after the old one was already moved aside to
# .prev) must restore /opt/dxberry exactly as it was and leave no .new/.old behind - a WiFi-only
# Pi must never end up without a working /opt/dxberry.
test_update_apply_dxberry_a_failed_second_rename_leaves_opt_intact() {
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc3
  dxb_update_set_prereleases on
  up_release_file 0.3.0-rc4
  (
    # shellcheck disable=SC2317  # invoked indirectly, as the real mv, by dxb_update_apply_dxberry
    mv() { if [[ "$*" == *"$DXB_OPT.new"* ]]; then return 1; fi; command mv "$@"; }
    dxb_update_apply_dxberry > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  )
  assert_eq "$(cat "$DXB_OPT/VERSION")" "0.3.0-rc3"
  [[ -e $DXB_OPT.new || -e $DXB_OPT.old ]] && _fail "no staging tree must be left behind after a failed swap"
  [[ -e $DXB_OPT.prev ]] && _fail "a failed swap must not leave a .prev either - nothing changed"
  assert_eq "$(cat "$TEST_TMP/provision-ran" 2> /dev/null)" ""
}

# up_swap FUNCTION: FUNCTION in a subshell whose mv and sync record themselves to $TEST_TMP/swap-log
# - each mv with the TERM/INT/HUP dispositions in effect at that moment (trap -p) - then FUNCTION's
# exit ("exit N") and the dispositions it left behind (after an "after:" line). An mv whose
# arguments are exactly the content of $TEST_TMP/mv-fail fails instead of running.
up_swap() {
  (
    # shellcheck disable=SC2317  # both invoked indirectly, as the real commands, by the function under test
    mv() {
      { echo "mv $*"; trap -p TERM INT HUP; } >> "$TEST_TMP/swap-log"
      if [[ -s $TEST_TMP/mv-fail && "$*" == "$(< "$TEST_TMP/mv-fail")" ]]; then return 1; fi
      command mv "$@"
    }
    # shellcheck disable=SC2317
    sync() { echo sync >> "$TEST_TMP/swap-log"; }
    "$@" > "$TEST_TMP/out" 2>&1
    echo "exit $?" >> "$TEST_TMP/swap-log"
    { echo "after:"; trap -p TERM INT HUP; } >> "$TEST_TMP/swap-log"
  )
}
UP_IGNORED=$'trap -- \'\' SIGTERM\ntrap -- \'\' SIGINT\ntrap -- \'\' SIGHUP'
# up_mv_ignored ARGS: 0 when the swap log's "mv ARGS" ran with TERM, INT and HUP ignored.
up_mv_ignored() { [[ $(grep -A3 -xF -- "mv $1" "$TEST_TMP/swap-log" | tail -n +2) == "$UP_IGNORED" ]]; }
# up_line PATTERN: the swap log's first line number that is exactly PATTERN (empty when none).
up_line() { grep -n -xF -- "$1" "$TEST_TMP/swap-log" | head -1 | cut -d: -f1; }
# up_synced_before ARGS: 0 when the swap log has a sync before its first "mv ARGS".
up_synced_before() {
  local s m
  s=$(up_line sync); m=$(up_line "mv $1")
  [[ -n $s && -n $m ]] && (( s < m ))
}

# The swap moment (spec 11.3): the unpacked tree reaches the disk (sync) before the first rename,
# and the renames run with TERM, INT and HUP ignored - a restart from the Power card between two of
# them would otherwise leave no /opt/dxberry on a WiFi-only Pi. Ignored, not trapped, so the mv
# children ignore them too; and only for the renames: the setup run afterwards is stoppable again.
test_update_apply_dxberry_renames_after_a_sync_and_ignore_term() {
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc3
  up_tree "$DXB_OPT.prev" 0.3.0-rc2
  dxb_update_set_prereleases on
  up_release_file 0.3.0-rc4
  up_swap dxb_update_apply_dxberry
  assert_eq "$(grep '^exit' "$TEST_TMP/swap-log")" "exit 0"
  assert_eq "$(cat "$DXB_OPT/VERSION") $(cat "$DXB_OPT.prev/VERSION")" "0.3.0-rc4 0.3.0-rc3"
  up_synced_before "-T $DXB_OPT.prev $DXB_OPT.old" || _fail "sync must run before the first rename: $(cat "$TEST_TMP/swap-log")"
  up_mv_ignored "-T $DXB_OPT.prev $DXB_OPT.old" || _fail "the .prev -> .old rename must run with TERM/INT/HUP ignored"
  up_mv_ignored "-T $DXB_OPT $DXB_OPT.prev" || _fail "the $DXB_OPT -> .prev rename must run with TERM/INT/HUP ignored"
  up_mv_ignored "-T $DXB_OPT.new $DXB_OPT" || _fail "the .new -> $DXB_OPT rename must run with TERM/INT/HUP ignored"
  # a sync after the swap too, and the release file's write (an mv -f after the renames) runs with
  # the signals back to their defaults
  (( $(grep -c -x sync "$TEST_TMP/swap-log") >= 2 )) || _fail "a sync must follow the swap too"
  assert_eq "$(grep -A1 '^mv -f ' "$TEST_TMP/swap-log" | grep -c '^trap')" "0"
  assert_eq "$(sed -n '/^after:$/,$p' "$TEST_TMP/swap-log")" "after:"
}

test_update_apply_dxberry_a_failed_rename_gives_term_back() {
  local f
  for f in "-T DXB_OPT.prev DXB_OPT.old" "-T DXB_OPT DXB_OPT.prev" "-T DXB_OPT.new DXB_OPT"; do
    up_env; up_provision_stub
    rm -rf "$DXB_OPT" "$DXB_OPT.prev" "$TEST_TMP/swap-log"
    up_tree "$DXB_OPT" 0.3.0-rc3
    up_tree "$DXB_OPT.prev" 0.3.0-rc2
    dxb_update_set_prereleases on
    up_release_file 0.3.0-rc4
    echo "${f//DXB_OPT/$DXB_OPT}" > "$TEST_TMP/mv-fail"
    up_swap dxb_update_apply_dxberry
    assert_eq "$(grep '^exit' "$TEST_TMP/swap-log")" "exit 6"
    assert_eq "$(sed -n '/^after:$/,$p' "$TEST_TMP/swap-log")" "after:"
    assert_eq "$(cat "$DXB_OPT/VERSION") $(cat "$DXB_OPT.prev/VERSION")" "0.3.0-rc3 0.3.0-rc2"
    [[ -e $DXB_OPT.new || -e $DXB_OPT.old ]] && _fail "no staging tree may be left behind ($f failed)"
    rm -f "$TEST_TMP/mv-fail"
  done
}

test_update_rollback_renames_after_a_sync_and_ignore_term() {
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc4
  up_tree "$DXB_OPT.prev" 0.3.0-rc3
  up_swap dxb_update_apply_rollback
  assert_eq "$(grep '^exit' "$TEST_TMP/swap-log")" "exit 0"
  up_synced_before "-T $DXB_OPT $DXB_OPT.next" || _fail "sync must run before the first rename: $(cat "$TEST_TMP/swap-log")"
  up_mv_ignored "-T $DXB_OPT $DXB_OPT.next" || _fail "the $DXB_OPT -> .next rename must run with TERM/INT/HUP ignored"
  up_mv_ignored "-T $DXB_OPT.prev $DXB_OPT" || _fail "the .prev -> $DXB_OPT rename must run with TERM/INT/HUP ignored"
  up_mv_ignored "-T $DXB_OPT.next $DXB_OPT.prev" || _fail "the .next -> .prev rename must run with TERM/INT/HUP ignored"
  assert_eq "$(grep -A1 '^mv -f ' "$TEST_TMP/swap-log" | grep -c '^trap')" "0"
  assert_eq "$(sed -n '/^after:$/,$p' "$TEST_TMP/swap-log")" "after:"
}

# Rollback's own failure branches: the first rename fails (nothing changed), the second fails (the
# current tree is put back). Either way exit 6, the signals back to their defaults.
test_update_rollback_failed_renames_change_nothing() {
  local f
  for f in "-T DXB_OPT DXB_OPT.next" "-T DXB_OPT.prev DXB_OPT"; do
    up_env; up_provision_stub
    rm -rf "$DXB_OPT" "$DXB_OPT.prev" "$DXB_OPT.next" "$TEST_TMP/swap-log" "$TEST_TMP/provision-ran"
    up_tree "$DXB_OPT" 0.3.0-rc4
    up_tree "$DXB_OPT.prev" 0.3.0-rc3
    sed -i 's/0.3.0-rc3/0.3.0-rc4/' "$DXB_RELEASE_FILE"
    echo "${f//DXB_OPT/$DXB_OPT}" > "$TEST_TMP/mv-fail"
    up_swap dxb_update_apply_rollback
    assert_eq "$(grep '^exit' "$TEST_TMP/swap-log")" "exit 6"
    assert_contains "$(cat "$TEST_TMP/out")" "nothing changed"
    assert_eq "$(cat "$DXB_OPT/VERSION") $(cat "$DXB_OPT.prev/VERSION")" "0.3.0-rc4 0.3.0-rc3"
    [[ -e $DXB_OPT.next ]] && _fail "no .next may be left behind ($f failed)"
    assert_file_contains "$DXB_RELEASE_FILE" "DXBERRY_VERSION=0.3.0-rc4"
    assert_eq "$(cat "$TEST_TMP/provision-ran" 2> /dev/null)" ""
    assert_eq "$(sed -n '/^after:$/,$p' "$TEST_TMP/swap-log")" "after:"
    rm -f "$TEST_TMP/mv-fail"
  done
}

test_update_apply_dxberry_reports_a_failed_setup_run() {
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc3
  dxb_update_set_prereleases on
  up_release_file 0.3.0-rc4
  echo 1 > "$TEST_TMP/provision-rc"
  dxb_update_apply_dxberry > /dev/null 2>&1; assert_eq "$?" "8"
  assert_eq "$(cat "$DXB_OPT/VERSION")" "0.3.0-rc4"
}

# When /etc/dxberry-release's own write does not take (its directory is not writable), the swap
# itself has already completed - this must be 8 (changed, a later step failed), never 6: a 6 here
# would offer the same update again and push the real previous tree out of .prev on the next run.
# Guarded like test_settings_write_keeps_the_previous_file_private: root writes through the
# permissions this test breaks, so the scenario cannot be forced that way as root.
test_update_apply_dxberry_reports_8_when_the_release_file_does_not_take() {
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc3
  dxb_update_set_prereleases on
  up_release_file 0.3.0-rc4
  if (( EUID != 0 )); then
    chmod 500 "$(dirname "$DXB_RELEASE_FILE")"
    dxb_update_apply_dxberry > "$TEST_TMP/out" 2>&1; local rc=$?
    chmod 700 "$(dirname "$DXB_RELEASE_FILE")"
    assert_eq "$rc" "8"
    assert_contains "$(cat "$TEST_TMP/out")" "does not match the new release record"
    assert_eq "$(cat "$DXB_OPT/VERSION")" "0.3.0-rc4"
  fi
}

# Two builds can share a version. A failed release-record rename must still be
# reported after the exchange, including when the suite runs as root.
test_update_rollback_requires_the_restored_commit_record() (
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc3
  up_tree "$DXB_OPT.prev" 0.3.0-rc3
  sed 's/abc1234/def5678/' "$DXB_RELEASE_FILE" > "$DXB_OPT.prev/RELEASE"
  mv() {
    if [[ ${*: -1} == "$DXB_RELEASE_FILE" ]]; then return 1; fi
    command mv "$@"
  }
  dxb_update_apply_rollback > "$TEST_TMP/out" 2>&1; assert_eq "$?" "8"
  assert_file_contains "$DXB_OPT/RELEASE" 'DXBERRY_COMMIT=def5678'
  assert_file_contains "$DXB_RELEASE_FILE" 'DXBERRY_COMMIT=abc1234'
  assert_file_contains "$TEST_TMP/out" 'does not match the restored release record'
  [[ ! -e $TEST_TMP/provision-ran ]] || _fail 'setup ran with stale release metadata'
)

# up_station_env: stand-ins for the station teardown: systemctl and nginx record to calls, a
# station unit and site exist, and nginx is active.
up_station_env() {
  export DXB_SYSTEMCTL=up_sc DXB_NGINX=up_nginx DXB_NGINX_DIR=$TEST_TMP/nginx DXB_SYSTEMD_DIR=$TEST_TMP/systemd
  mkdir -p "$DXB_NGINX_DIR/sites-enabled" "$DXB_NGINX_DIR/sites-available" "$DXB_SYSTEMD_DIR"
  : > "$DXB_SYSTEMD_DIR/dxberryd.service"
  : > "$DXB_NGINX_DIR/sites-available/dxberry-dxberry.conf"
  ln -s "$DXB_NGINX_DIR/sites-available/dxberry-dxberry.conf" "$DXB_NGINX_DIR/sites-enabled/dxberry-dxberry.conf"
  : > "$DXB_NGINX_DIR/sites-available/dxberry-pat.conf"
  : > "$TEST_TMP/calls"
}
up_sc() {
  if [[ $1 == show && ${*: -1} == dxberry-radio-reconcile.* ]]; then
    # Keep absence queries observable without counting them as station changes.
    echo "systemctl $*" >> "$TEST_TMP/queue-manager-reads"
    printf 'LoadState=not-found\nActiveState=inactive\nJob=\n'
    return 0
  fi
  echo "systemctl $*" >> "$TEST_TMP/calls"
  return 0
}
up_nginx() { echo "nginx $*" >> "$TEST_TMP/calls"; return 0; }

test_update_rollback_to_a_tree_without_the_station_tears_it_down() (
  up_env; up_provision_stub; up_station_env
  up_tree "$DXB_OPT" 0.5.0-rc1
  up_tree "$DXB_OPT.prev" 0.4.0
  rm -f "$DXB_OPT.prev/bin/dxberryd"
  assert_ok dxb_update_apply_rollback > /dev/null 2>&1
  assert_eq "$(grep -E '^(systemctl|nginx)' "$TEST_TMP/calls" | tr '\n' '|')" \
    "systemctl disable --now dxberryd.service|systemctl daemon-reload|systemctl is-active --quiet nginx|nginx -t|systemctl reload nginx|"
  [[ ! -e $DXB_SYSTEMD_DIR/dxberryd.service ]] || _fail "the unit file is still there"
  [[ ! -e $DXB_NGINX_DIR/sites-enabled/dxberry-dxberry.conf && ! -L $DXB_NGINX_DIR/sites-enabled/dxberry-dxberry.conf ]] || _fail "the enabled site is still there"
  [[ ! -e $DXB_NGINX_DIR/sites-available/dxberry-dxberry.conf ]] || _fail "the available site is still there"
  [[ -e $DXB_NGINX_DIR/sites-available/dxberry-pat.conf ]] || _fail "another site was removed"
  # before the restored tree's setup ran
  assert_contains "$(cat "$TEST_TMP/provision-ran")" "LIB=$DXB_OPT/lib"
)

test_update_rollback_to_a_tree_with_the_station_leaves_it_alone() (
  up_env; up_provision_stub; up_station_env
  up_tree "$DXB_OPT" 0.5.0-rc2
  up_tree "$DXB_OPT.prev" 0.5.0-rc1
  : > "$DXB_OPT.prev/bin/dxberryd"
  assert_ok dxb_update_apply_rollback > /dev/null 2>&1
  assert_eq "$(grep -cE '^(systemctl|nginx)' "$TEST_TMP/calls")" "0"
  [[ -e $DXB_SYSTEMD_DIR/dxberryd.service && -L $DXB_NGINX_DIR/sites-enabled/dxberry-dxberry.conf ]] || _fail "the station was torn down"
)

# up_station_env's stand-ins stay inside those tests' subshells
test_update_station_env_does_not_leak_into_later_tests() (
  local v
  # a clean slate, so only a leak from the two tests below can set these
  unset DXB_SYSTEMCTL DXB_NGINX DXB_NGINX_DIR DXB_SYSTEMD_DIR
  test_update_rollback_to_a_tree_without_the_station_tears_it_down > /dev/null 2>&1
  test_update_rollback_to_a_tree_with_the_station_leaves_it_alone > /dev/null 2>&1
  for v in DXB_SYSTEMCTL DXB_NGINX DXB_NGINX_DIR DXB_SYSTEMD_DIR; do
    [[ -z ${!v+x} ]] || _fail "$v leaked: ${!v}"
  done
)

test_update_rollback_swaps_back_and_forth() {
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc4
  up_tree "$DXB_OPT.prev" 0.3.0-rc3
  # .prev carries its own RELEASE (as dxb_update_apply_dxberry now leaves behind): the commit
  # comes from there, never invented as "unknown" for a tree that really does have one on record
  printf 'DXBERRY_VERSION=0.3.0-rc3\nDXBERRY_COMMIT=deadbee\nDXBERRY_BUILD_DATE=2026-09-01T00:00:00Z\n' > "$DXB_OPT.prev/RELEASE"
  assert_ok dxb_update_apply_rollback > /dev/null 2>&1
  assert_eq "$(cat "$DXB_OPT/VERSION") $(cat "$DXB_OPT.prev/VERSION")" "0.3.0-rc3 0.3.0-rc4"
  assert_file_contains "$DXB_RELEASE_FILE" "DXBERRY_VERSION=0.3.0-rc3"
  assert_file_contains "$DXB_RELEASE_FILE" "DXBERRY_COMMIT=deadbee"
  assert_contains "$(cat "$TEST_TMP/provision-ran")" "LIB=$DXB_OPT/lib"
  assert_ok dxb_update_apply_rollback > /dev/null 2>&1
  assert_eq "$(cat "$DXB_OPT/VERSION")" "0.3.0-rc4"
  rm -rf "$DXB_OPT.prev"
  dxb_update_apply_rollback > /dev/null 2>&1; assert_eq "$?" "6"
  assert_eq "$(cat "$DXB_OPT/VERSION")" "0.3.0-rc4"
}

# /etc/dxberry-release carries lines the image itself writes (DIETPI_IMAGE, DIETPI_IMAGE_SHA256 -
# see build/build-image.sh) that have nothing to do with DXBerry's own version; neither an update
# nor a rollback may erase them, and a tree with no RELEASE of its own (the image's original
# install) still gets a real commit recorded before it becomes .prev, for the rollback after that.
test_update_dxberry_release_keeps_other_lines_through_update_and_rollback() {
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc3
  printf 'DXBERRY_VERSION=0.3.0-rc3\nDXBERRY_COMMIT=abc1234\nDXBERRY_BUILD_DATE=2026-10-06T00:00:00Z\nDIETPI_IMAGE=DietPi_RPi234-ARMv8-Trixie.img.xz\nDIETPI_IMAGE_SHA256=deadbeefcafe\n' > "$DXB_RELEASE_FILE"
  dxb_update_set_prereleases on
  up_release_file 0.3.0-rc4
  assert_ok dxb_update_apply_dxberry > /dev/null 2>&1
  assert_file_contains "$DXB_RELEASE_FILE" "DIETPI_IMAGE=DietPi_RPi234-ARMv8-Trixie.img.xz"
  assert_file_contains "$DXB_RELEASE_FILE" "DIETPI_IMAGE_SHA256=deadbeefcafe"
  assert_file_contains "$DXB_RELEASE_FILE" "DXBERRY_VERSION=0.3.0-rc4"
  assert_ok dxb_update_apply_rollback > /dev/null 2>&1
  assert_file_contains "$DXB_RELEASE_FILE" "DIETPI_IMAGE=DietPi_RPi234-ARMv8-Trixie.img.xz"
  assert_file_contains "$DXB_RELEASE_FILE" "DIETPI_IMAGE_SHA256=deadbeefcafe"
  assert_file_contains "$DXB_RELEASE_FILE" "DXBERRY_VERSION=0.3.0-rc3"
  assert_file_contains "$DXB_RELEASE_FILE" "DXBERRY_COMMIT=abc1234"
}

# A link of ours (one that points into $DXB_OPT/bin/) left dangling by a tree change - e.g.
# dxberry-update after a rollback to a tree that predates it - is removed; a dangling link that
# points somewhere else entirely is left alone (it is not this function's business).
test_update_links_program_state_and_removes_its_link_for_an_older_tree() {
  up_env
  up_tree "$DXB_OPT" 0.5.0-rc4
  : > "$DXB_OPT/bin/dxberry-program-state"
  chmod 755 "$DXB_OPT/bin/dxberry-program-state"
  dxb_update_link_commands
  assert_eq "$(readlink "$DXB_SBIN/dxberry-program-state")" "$DXB_OPT/bin/dxberry-program-state"
  rm "$DXB_OPT/bin/dxberry-program-state"
  dxb_update_link_commands
  [[ ! -L $DXB_SBIN/dxberry-program-state ]] || _fail "older tree retained a dangling generation-helper link"
}

test_update_link_commands_drops_only_a_dangling_link_of_ours() {
  up_env
  up_tree "$DXB_OPT" 0.3.0-rc3
  rm -f "$DXB_OPT/bin/dxberry-update"
  dxb_update_link_commands
  [[ -L $DXB_SBIN/dxberry-config ]] || _fail "existing commands must still be linked"
  ln -sf "$DXB_OPT/bin/dxberry-update" "$DXB_SBIN/dxberry-update"
  ln -sf /nonexistent/elsewhere "$DXB_SBIN/dxberry-elsewhere"
  dxb_update_link_commands
  [[ -L $DXB_SBIN/dxberry-update ]] && _fail "a dangling link of ours must be removed"
  [[ -L $DXB_SBIN/dxberry-elsewhere ]] || _fail "a dangling link pointing elsewhere must be left alone"
}

test_update_apply_graywolf_installs_rebuilds_and_restarts() {
  up_env
  (
    dpkg-query() { if [[ -f $TEST_TMP/gw-new ]]; then printf 'installed 0.14.14\n'; else printf 'installed 0.14.13\n'; fi; }
    dxb_gw_install() { echo "install UPGRADE=${DXB_GW_UPGRADE:-unset}" >> "$TEST_TMP/calls"; touch "$TEST_TMP/gw-new"; }
    dxb_gw_history_in_ram() { echo "history drop-in" >> "$TEST_TMP/calls"; }
    systemctl() { echo "systemctl $*" >> "$TEST_TMP/calls"; }
    dxb_update_apply_graywolf > /dev/null 2>&1 || exit 1
  ) || _fail "the Graywolf update failed"
  assert_eq "$(tr '\n' '|' < "$TEST_TMP/calls")" "systemctl is-active --quiet graywolf.service|install UPGRADE=1|history drop-in|systemctl restart graywolf.service|systemctl is-active --quiet graywolf.service|"
  # pinned: nothing installed, and a regression can never fall through to the real dpkg-query/systemctl
  printf 'PASSWORD=<applied>\nGRAYWOLF_VERSION=v0.14.13\n' > "$DXB_BOOT_DIR/dxberry.txt"; : > "$TEST_TMP/calls"
  (
    # shellcheck disable=SC2317  # defensive stand-ins; must never actually be invoked
    dpkg-query() { echo "unexpected dpkg-query call" >> "$TEST_TMP/calls"; printf 'installed 0.0.0\n'; }
    # shellcheck disable=SC2317
    systemctl() { echo "unexpected systemctl call" >> "$TEST_TMP/calls"; }
    dxb_gw_install() { echo install >> "$TEST_TMP/calls"; }
    dxb_update_apply_graywolf > "$TEST_TMP/out" 2>&1
  )
  assert_eq "$(cat "$TEST_TMP/calls")" ""
  assert_contains "$(cat "$TEST_TMP/out")" "pinned"
}

# The real graywolf .deb stops the service while it upgrades and does not start it again, so a
# "restart only if running" after the install never brought it back (the rc4 bug seen on the Pi).
# What counts is whether Graywolf ran BEFORE the install: running -> running on the new version;
# stopped on purpose -> left stopped; a restart that does not bring it up -> 8.
up_gw_systemctl() {
  echo "systemctl $*" >> "$TEST_TMP/calls"
  case $1 in
    is-active) [[ -f $TEST_TMP/gw-active ]] ;;
    restart | start) [[ -f $TEST_TMP/gw-start-fails ]] || touch "$TEST_TMP/gw-active" ;;
    try-restart) if [[ -f $TEST_TMP/gw-active ]]; then touch "$TEST_TMP/gw-active"; fi ;;
    *) return 0 ;;
  esac
}
test_update_apply_graywolf_brings_back_a_graywolf_the_package_stopped() {
  up_env
  local rc
  touch "$TEST_TMP/gw-active"
  (
    dpkg-query() { if [[ -f $TEST_TMP/gw-new ]]; then printf 'installed 0.14.14\n'; else printf 'installed 0.14.13\n'; fi; }
    # like the real package: the upgrade stops graywolf.service and leaves it stopped
    dxb_gw_install() { rm -f "$TEST_TMP/gw-active"; touch "$TEST_TMP/gw-new"; }
    dxb_gw_history_in_ram() { :; }
    systemctl() { up_gw_systemctl "$@"; }
    dxb_update_apply_graywolf > "$TEST_TMP/out" 2>&1
  )
  rc=$?
  assert_eq "$rc" "0"
  assert_ok test -f "$TEST_TMP/gw-active"
  # stopped on purpose before the update: stays stopped
  rm -f "$TEST_TMP/gw-active" "$TEST_TMP/gw-new"; : > "$TEST_TMP/calls"
  (
    dpkg-query() { if [[ -f $TEST_TMP/gw-new ]]; then printf 'installed 0.14.14\n'; else printf 'installed 0.14.13\n'; fi; }
    dxb_gw_install() { rm -f "$TEST_TMP/gw-active"; touch "$TEST_TMP/gw-new"; }
    dxb_gw_history_in_ram() { :; }
    systemctl() { up_gw_systemctl "$@"; }
    dxb_update_apply_graywolf > "$TEST_TMP/out" 2>&1
  )
  rc=$?
  assert_eq "$rc" "0"
  assert_fails test -f "$TEST_TMP/gw-active"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "restart"
  # ran before, but does not come back: 8 (installed, a later step failed), and it says so
  touch "$TEST_TMP/gw-active" "$TEST_TMP/gw-start-fails"; rm -f "$TEST_TMP/gw-new"
  (
    dpkg-query() { if [[ -f $TEST_TMP/gw-new ]]; then printf 'installed 0.14.14\n'; else printf 'installed 0.14.13\n'; fi; }
    dxb_gw_install() { rm -f "$TEST_TMP/gw-active"; touch "$TEST_TMP/gw-new"; }
    dxb_gw_history_in_ram() { :; }
    systemctl() { up_gw_systemctl "$@"; }
    dxb_update_apply_graywolf > "$TEST_TMP/out" 2>&1
  )
  rc=$?
  assert_eq "$rc" "8"
  assert_contains "$(cat "$TEST_TMP/out")" "is not running"
}

# dpkg stops the old Graywolf (prerm) before it unpacks; when the install then fails with the
# version unchanged, nothing changed - but a Graywolf that ran before must run again.
test_update_apply_graywolf_failed_install_starts_a_graywolf_it_stopped() {
  up_env
  local rc
  touch "$TEST_TMP/gw-active"
  (
    dpkg-query() { printf 'installed 0.14.13\n'; }
    dxb_gw_install() { rm -f "$TEST_TMP/gw-active"; return 1; }
    dxb_gw_history_in_ram() { :; }
    systemctl() { up_gw_systemctl "$@"; }
    dxb_update_apply_graywolf > "$TEST_TMP/out" 2>&1
  )
  rc=$?
  assert_eq "$rc" "6"
  assert_ok test -f "$TEST_TMP/gw-active"
}

# Exit 8 means "installed, but a later step failed" - it must never be returned when nothing
# actually changed. An offline/failed install with the version unchanged is 6, no restart (and,
# symmetrically, an install that succeeds but changes nothing - already at the latest - restarts
# nothing either).
test_update_apply_graywolf_failed_install_or_unchanged_never_restarts() {
  up_env
  (
    dpkg-query() { printf 'installed 0.14.13\n'; }
    dxb_gw_install() { echo "install UPGRADE=${DXB_GW_UPGRADE:-unset}" >> "$TEST_TMP/calls"; return 1; }
    dxb_gw_history_in_ram() { echo "history drop-in" >> "$TEST_TMP/calls"; }
    systemctl() { echo "systemctl $*" >> "$TEST_TMP/calls"; }
    dxb_update_apply_graywolf > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  )
  assert_not_contains "$(cat "$TEST_TMP/calls")" "start"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "history drop-in"
  : > "$TEST_TMP/calls"
  (
    dpkg-query() { printf 'installed 0.14.14\n'; }
    dxb_gw_install() { echo install >> "$TEST_TMP/calls"; }
    dxb_gw_history_in_ram() { echo "history drop-in" >> "$TEST_TMP/calls"; }
    systemctl() { echo "systemctl $*" >> "$TEST_TMP/calls"; }
    assert_ok dxb_update_apply_graywolf > /dev/null 2>&1
  )
  assert_not_contains "$(cat "$TEST_TMP/calls")" "start"
}

# A pin in dxberry.txt must never be silently ignored because the file could not be read.
test_update_apply_graywolf_refuses_without_a_readable_config() {
  up_env
  rm -f "$DXB_BOOT_DIR/dxberry.txt"
  (
    # shellcheck disable=SC2317
    dpkg-query() { echo "unexpected dpkg-query call" >> "$TEST_TMP/calls"; printf 'installed 0.0.0\n'; }
    # shellcheck disable=SC2317
    systemctl() { echo "unexpected systemctl call" >> "$TEST_TMP/calls"; }
    dxb_gw_install() { echo install >> "$TEST_TMP/calls"; }
    dxb_update_apply_graywolf > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  )
  assert_eq "$(cat "$TEST_TMP/calls")" ""
}

test_update_apply_system_upgrades_without_questions() {
  up_env
  assert_ok dxb_update_apply_system > /dev/null 2>&1
  assert_contains "$(cat "$TEST_TMP/calls")" "dpkg --configure -a"
  assert_contains "$(cat "$TEST_TMP/calls")" "apt-get update"
  assert_contains "$(cat "$TEST_TMP/calls")" "apt-get -y --no-install-recommends -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold upgrade"
  # only the refresh fails: no upgrade is attempted
  echo update > "$TEST_TMP/apt-fail-on"; echo 100 > "$TEST_TMP/apt-rc"
  dxb_update_apply_system > /dev/null 2>&1; assert_eq "$?" "6"
  # only the real upgrade carries -y; simulation still succeeds
  echo -y > "$TEST_TMP/apt-fail-on"
  dxb_update_apply_system > /dev/null 2>&1; assert_eq "$?" "8"
}

# A kernel or firmware package is only used after a restart: once such an upgrade succeeded, the
# restart flag is written (where the page and dxberry-update job look) and the job says so. Not for
# other packages, and not when the upgrade failed.
test_update_apply_system_flags_a_restart_after_a_kernel_or_firmware_upgrade() {
  local p
  for p in linux-image-6.12.47+rpt-rpi-v8 raspi-firmware raspberrypi-kernel raspberrypi-bootloader firmware-brcm80211; do
    up_env
    rm -f "$DXB_REBOOT_FLAG" "$TEST_TMP/apt-fail-on" "$TEST_TMP/apt-rc"
    printf 'Inst libfoo1 [1.0] (1.1 Debian:13/stable [arm64])\nInst %s [1] (2 Debian:13/stable [arm64])\n' "$p" > "$TEST_TMP/apt-sim"
    dxb_update_apply_system > "$TEST_TMP/out" 2>&1; assert_eq "$?" "0"
    assert_file_contains "$DXB_REBOOT_FLAG" "System restart required"
    assert_contains "$(cat "$TEST_TMP/out")" "a restart is needed to use the new kernel or firmware"
  done
  # the list is what apt-get would upgrade, asked after apt-get update
  assert_eq "$(grep -n 'apt-get' "$TEST_TMP/calls" | grep -c -- ' -s ')" "1"
  if (( $(grep -n '^apt-get update' "$TEST_TMP/calls" | cut -d: -f1) > $(grep -n '^apt-get -s ' "$TEST_TMP/calls" | cut -d: -f1) )); then
    _fail "the upgrade list must be asked for after apt-get update: $(cat "$TEST_TMP/calls")"
  fi
  # other packages: no restart
  up_env; rm -f "$DXB_REBOOT_FLAG"
  dxb_update_apply_system > "$TEST_TMP/out" 2>&1; assert_eq "$?" "0"
  [[ -e $DXB_REBOOT_FLAG ]] && _fail "an upgrade without a kernel or firmware package needs no restart"
  assert_not_contains "$(cat "$TEST_TMP/out")" "restart"
  # a failed upgrade: no restart flag
  printf 'Inst linux-image-6.12.47+rpt-rpi-v8 [1] (2 Debian:13/stable [arm64])\n' > "$TEST_TMP/apt-sim"
  # only the real upgrade carries -y: the list is still read, the upgrade itself fails
  printf -- '-y\n' > "$TEST_TMP/apt-fail-on"
  dxb_update_apply_system > "$TEST_TMP/out" 2>&1; assert_eq "$?" "8"
  [[ -e $DXB_REBOOT_FLAG ]] && _fail "a failed upgrade writes no restart flag"
  rm -f "$TEST_TMP/apt-fail-on"
  return 0
}

# An interrupted dpkg must be healed before anything else runs; if it cannot be healed, apt-get is
# never called at all (nothing changed yet).
test_update_apply_system_never_calls_apt_when_dpkg_configure_fails() {
  up_env
  echo 1 > "$TEST_TMP/dpkg-rc"
  dxb_update_apply_system > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_contains "$(cat "$TEST_TMP/out")" "dpkg --configure -a failed"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "apt-get"
}

# up_cli ARGS...: dxberry-update's main in a subshell with stubs; stdout $TEST_TMP/out, stderr $TEST_TMP/err.
up_cli() {
  (
    source "$DXB_ROOT/provision/bin/dxberry-update"
    dxb_require_root() { :; }
    systemctl() { echo "systemctl $*" >> "$TEST_TMP/calls"; case $1 in is-active) grep -qx "${*: -1}" "$TEST_TMP/active" 2> /dev/null ;; *) return 0 ;; esac; }
    journalctl() { printf 'downloading dxberry-pi-0.3.0-rc4.tar.gz\nrunning the setup\ndxberry-job-x.service: Failed to open /run/systemd/transient/dxberry-job-x.service: No such file or directory\n'; }
    dpkg-query() { printf 'installed 0.14.13\n'; }
    main "$@"
  ) > "$TEST_TMP/out" 2> "$TEST_TMP/err"
}
up_cli_env() {
  up_env
  # shellcheck disable=SC2031  # exported here, only ever read (never set) inside up_cli's subshell
  export DXB_SYSTEMD_RUN=up_systemd_run DXB_UPDATE_CMD=/opt/dxberry/bin/dxberry-update DXB_CONFIG_JOB_FILE=$TEST_TMP/run/config-job.json \
    DXB_NETSAFE_DIR=$TEST_TMP/state/network-snapshot
  : > "$TEST_TMP/active"
}
up_systemd_run() { echo "systemd-run $*" >> "$TEST_TMP/calls"; [[ ! -f $TEST_TMP/systemd-run-fails ]]; }

test_update_cli_check() {
  up_cli_env
  assert_ok up_cli check --json
  assert_eq "$(jq -r '.graywolf.latest, .system.count' "$TEST_TMP/out" | tr '\n' ' ')" "0.14.14 2 "
  assert_ok up_cli check
  assert_contains "$(cat "$TEST_TMP/out")" "Graywolf 0.14.13 -> 0.14.14"
  : > "$TEST_TMP/calls"
  assert_ok up_cli check --json
  assert_eq "$(jq -r '.cached' "$TEST_TMP/out")" "true"
  assert_ok up_cli check --refresh --json
  assert_eq "$(jq -r '.cached' "$TEST_TMP/out")" "false"
}

test_update_cli_starts_jobs_and_refuses_while_busy() {
  local unit
  up_cli_env
  assert_ok up_cli graywolf --json
  unit=$(jq -r '.job' "$TEST_TMP/out")
  assert_contains "$unit" "dxberry-job-update-graywolf-"
  assert_contains "$(cat "$TEST_TMP/calls")" "--unit=$unit --description=DXBerry update (graywolf) /opt/dxberry/bin/dxberry-update apply graywolf"
  echo "$unit" > "$TEST_TMP/active"
  up_cli system --json; assert_eq "$?" "5"
  assert_contains "$(cat "$TEST_TMP/err")" "still running"
  # a settings job is busy too
  : > "$TEST_TMP/active"
  printf '{"unit":"dxberry-job-config-1"}\n' > "$DXB_CONFIG_JOB_FILE"; echo dxberry-job-config-1 > "$TEST_TMP/active"
  up_cli system --json; assert_eq "$?" "5"
  assert_contains "$(cat "$TEST_TMP/err")" "settings"
  : > "$TEST_TMP/active"
  touch "$TEST_TMP/systemd-run-fails"
  up_cli system --json; assert_eq "$?" "6"
}

# up_wait_for FILE: wait up to five seconds for FILE to appear (`command sleep`: another test file
# leaves a no-op sleep() function in this shared shell).
up_wait_for() { local i; for (( i = 0; i < 100; i++ )); do [[ -e $1 ]] && return 0; command sleep 0.05; done; return 1; }

# One lock for settings and updates: an update start also takes dxberry-config's own lock, so it
# never starts while a settings change is being started, kept or undone; and it refuses while a
# network change waits to be kept or undone (its timer may yet run the provisioner's network files
# back). Exit 5 either way, and nothing started.
test_update_cli_shares_the_settings_lock_and_waits_for_a_network_change() {
  local pid
  up_cli_env
  if command -v flock > /dev/null 2>&1; then
    ( exec 8> "$DXB_RUN_DIR/config.lock"; flock 8; : > "$TEST_TMP/held"; exec sleep 10 ) &
    pid=$!
    up_wait_for "$TEST_TMP/held" || _fail "the background holder never took the settings lock"
    DXB_CONFIG_LOCK_WAIT=1 up_cli system --json; assert_eq "$?" "5"
    assert_contains "$(cat "$TEST_TMP/err")" "settings change"
    assert_not_contains "$(cat "$TEST_TMP/calls")" "systemd-run"
    kill "$pid" 2> /dev/null; wait "$pid" 2> /dev/null
  fi
  : > "$TEST_TMP/calls"
  mkdir -p "$DXB_NETSAFE_DIR"; : > "$DXB_NETSAFE_DIR/manifest"
  up_cli system --json; assert_eq "$?" "5"
  assert_contains "$(cat "$TEST_TMP/err")" "network change"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "systemd-run"
  rm -rf "$DXB_NETSAFE_DIR"
  assert_ok up_cli system --json
}

# A start that fails must not erase the last job's result (the page would lose what happened); one
# that succeeds drops it, so the new job's state never shows the old exit. A copy of the command
# left from an earlier job is removed whatever the kind.
test_update_cli_start_keeps_the_last_result_until_a_job_starts() {
  up_cli_env
  echo '{"exit":8,"finished":1700000000}' > "$DXB_UPDATE_RESULT"
  mkdir -p "$DXB_UPDATE_WORK/run/bin"; : > "$DXB_UPDATE_WORK/run/bin/dxberry-update"
  touch "$TEST_TMP/systemd-run-fails"
  up_cli system --json; assert_eq "$?" "6"
  assert_eq "$(cat "$DXB_UPDATE_RESULT" 2> /dev/null)" '{"exit":8,"finished":1700000000}'
  rm -f "$TEST_TMP/systemd-run-fails"
  assert_ok up_cli graywolf --json
  [[ -e $DXB_UPDATE_RESULT ]] && _fail "a started job drops the last result"
  [[ -e $DXB_UPDATE_WORK/run ]] && _fail "a leftover copy of the command is removed for every kind"
  assert_eq "$(find "$DXB_RUN_DIR" -name 'update-result*' | wc -l)" "0"
}

# A job file that does not parse is no job (null), never an empty line the page cannot parse.
test_update_cli_job_with_a_corrupt_job_file() {
  up_cli_env
  echo '{"unit":"dxberry-job-up' > "$DXB_UPDATE_JOB_FILE"
  assert_ok up_cli job --json
  assert_eq "$(jq -c '.job' "$TEST_TMP/out")" "null"
  assert_eq "$(wc -l < "$TEST_TMP/out")" "1"
  assert_ok up_cli job
  assert_contains "$(cat "$TEST_TMP/out")" "no update yet"
  # a result that does not parse leaves the job itself readable
  printf '{"unit":"dxberry-job-update-system-1","kind":"system","started":1}\n' > "$DXB_UPDATE_JOB_FILE"
  echo 'garbage' > "$DXB_UPDATE_RESULT"
  assert_ok up_cli job --json
  assert_eq "$(jq -c '[.job.kind, .job.state, .job.exit]' "$TEST_TMP/out")" '["system","ended",null]'
}

test_update_cli_dxberry_job_runs_from_a_copy() {
  up_cli_env
  up_tree "$DXB_OPT" 0.3.0-rc3
  assert_ok up_cli dxberry --json
  # the job replaces /opt/dxberry, so it runs this command from a copy under the work directory
  assert_contains "$(cat "$TEST_TMP/calls")" "env DXB_LIB=$DXB_UPDATE_WORK/run/lib $DXB_UPDATE_WORK/run/bin/dxberry-update apply dxberry"
  [[ -x $DXB_UPDATE_WORK/run/bin/dxberry-update && -f $DXB_UPDATE_WORK/run/lib/update.sh ]] || _fail "the copy must be complete"
}

test_update_cli_apply_records_the_result_and_drops_the_cache() {
  up_cli_env
  echo '{"checked_at":1}' > "$DXB_UPDATE_CACHE"
  (
    source "$DXB_ROOT/provision/bin/dxberry-update"
    dxb_require_root() { :; }
    dxb_update_apply_system() { echo "upgrading"; return 8; }
    main apply system
  ) > /dev/null 2>&1; assert_eq "$?" "8"
  assert_eq "$(jq -r '.exit' "$DXB_UPDATE_RESULT")" "8"
  [[ -e $DXB_UPDATE_CACHE ]] && _fail "a finished job drops the cached check"
  return 0
}

# dxberry-update's own log handling (the rc3 bug class): its own lines go to the journal only
# (DXB_LOG_FILE=/dev/null in the job), but the setup run it starts gets the real provision log -
# the DXB_LOG_FILE it was started with - even when no DXB_PROVISION_LOG is set; never /dev/null.
test_update_cli_apply_hands_the_setup_run_the_real_log() {
  local rc
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc4
  up_tree "$DXB_OPT.prev" 0.3.0-rc3
  (
    unset DXB_PROVISION_LOG
    # shellcheck disable=SC2031  # set only inside this subshell, on purpose: the command's own start
    export DXB_LOG_FILE=$TEST_TMP/real-provision.log
    source "$DXB_ROOT/provision/bin/dxberry-update"
    dxb_require_root() { :; }
    main apply rollback
  ) > "$TEST_TMP/out" 2>&1
  rc=$?
  assert_eq "$rc" "0"
  assert_eq "$(sed -n 's/.*LOG=\([^ ]*\) .*/\1/p' "$TEST_TMP/provision-ran")" "$TEST_TMP/real-provision.log"
  assert_eq "$(cat "$DXB_OPT/VERSION")" "0.3.0-rc3"
}

# Simulate a completed version-2 worker for the currently admitted request.
up_cli_bound_result() {
  (umask 077; : > "$DXB_RUN_DIR/update-apply.lock")
  jq -cn --slurpfile job "$DXB_UPDATE_JOB_FILE" --argjson rc "$1" \
    '{version:2,run_id:$job[0].run_id,unit:$job[0].unit,exit:$rc,finished:1700000000}' > "$DXB_UPDATE_RESULT"
}

test_update_cli_job_reports() {
  local unit
  up_cli_env
  assert_ok up_cli job --json
  assert_eq "$(jq -c '.job' "$TEST_TMP/out")" "null"
  up_cli system --json; unit=$(jq -r '.job' "$TEST_TMP/out"); echo "$unit" > "$TEST_TMP/active"
  assert_ok up_cli job --json
  assert_eq "$(jq -r '.job.kind, .job.state' "$TEST_TMP/out" | tr '\n' ' ')" "system running "
  assert_eq "$(jq -c '.job.lines' "$TEST_TMP/out")" '["downloading dxberry-pi-0.3.0-rc4.tar.gz","running the setup"]'
  : > "$TEST_TMP/active"; up_cli_bound_result 0
  assert_ok up_cli job --json
  assert_eq "$(jq -r '.job.state, .job.exit' "$TEST_TMP/out" | tr '\n' ' ')" "finished 0 "
}

# Task 10: every start answers with its unit under a top-level "job"; "job --json" has one shape
# (now, job: null | {unit, kind, name, state, status, exit, lines}) whatever the job.
test_update_cli_every_start_answers_with_its_unit() {
  local k unit
  up_cli_env
  # dxberry and rollback run from a copy of the installed tree
  up_tree "$DXB_OPT" 0.3.0-rc4
  for k in graywolf dxberry rollback system "app wsjtx"; do
    : > "$TEST_TMP/active"; rm -f "$DXB_UPDATE_RESULT"
    # shellcheck disable=SC2086  # "app NAME" is two words
    assert_ok up_cli $k --json
    unit=$(jq -r '.job' "$TEST_TMP/out")
    assert_contains "$unit" "dxberry-job-update-"
    assert_eq "$(jq -r '.kind' "$TEST_TMP/out")" "${k%% *}"
  done
  # the same unit is what job --json follows
  echo "$unit" > "$TEST_TMP/active"
  assert_ok up_cli job --json
  assert_eq "$(jq -r '.job.unit' "$TEST_TMP/out")" "$unit"
  assert_eq "$(jq -c '[.job | (.unit|type), (.kind|type), .name, .state, .status, .exit, (.lines|type)] + [(.now|type)]' "$TEST_TMP/out")" \
    "[\"string\",\"string\",\"wsjtx\",\"running\",\"running\",null,\"array\",\"number\"]"
  : > "$TEST_TMP/active"; up_cli_bound_result 0
  up_cli job --json; assert_eq "$(jq -r '.job.status' "$TEST_TMP/out")" "done"
  up_cli_bound_result 8
  up_cli job --json; assert_eq "$(jq -r '.job.status' "$TEST_TMP/out")" "failed"
  # a job with no name still has the key
  printf '{"unit":"dxberry-job-update-system-1","kind":"system","started":1}\n' > "$DXB_UPDATE_JOB_FILE"
  up_cli job --json; assert_eq "$(jq -c '.job | has("name")' "$TEST_TMP/out")" "true"
  # nothing started: no job
  rm -f "$DXB_UPDATE_JOB_FILE"
  up_cli job --json; assert_eq "$(jq -c '[.job, (.now|type)]' "$TEST_TMP/out")" '[null,"number"]'
}

test_update_cli_prereleases_and_usage() {
  up_cli_env
  echo '{"checked_at":1}' > "$DXB_UPDATE_CACHE"
  assert_ok up_cli prereleases on --json
  assert_eq "$(cat "$TEST_TMP/out")" '{"ok":true,"include_prereleases":true}'
  [[ -e $DXB_UPDATE_CACHE ]] && _fail "switching pre-releases drops the cached check"
  up_cli prereleases sometimes; assert_eq "$?" "2"
  up_cli; assert_eq "$?" "2"
  up_cli frobnicate; assert_eq "$?" "2"
  up_cli apply nonsense; assert_eq "$?" "2"
  assert_ok up_cli -h
  assert_contains "$(cat "$TEST_TMP/out")" "rollback"
}

# ---- program updates (Task 14) -------------------------------------------------------------
# up_apps_env: up_env, then the programs' stand-ins: WSJT-X 3.0.2 installed (upstream newest 3.0.3),
# a session of it running on radio1 and none on radio2.
up_apps_env() {
  fx_apps_env
  systemctl() { fx_systemctl "$@"; }
  AP_INSTALLED=wsjtx=3.0.2
  ap_release WSJTX/wsjtx v3.0.3 wsjtx-3.0.3-linux-aarch64.deb
  echo deb > "$TEST_TMP/http/wsjtx-3.0.3-linux-aarch64.deb"
  echo dxberry-screen@wsjtx-radio1.service > "$TEST_TMP/active"
  : > "$TEST_TMP/calls"
}

test_update_app_restarts_the_sessions_that_ran() {
  up_env; up_apps_env
  assert_ok dxb_update_apply_app wsjtx > "$TEST_TMP/out"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl stop dxberry-screen@wsjtx-radio1.service"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl --no-block start dxberry-screen@wsjtx-radio1.service"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "start dxberry-screen@wsjtx-radio2.service"
  assert_contains "$(cat "$TEST_TMP/calls")" "apt-get install -y --no-install-recommends $DXB_APPS_WORK/wsjtx-3.0.3-linux-aarch64.deb"
}
test_update_app_exit_8_when_a_session_does_not_return() {
  up_env; up_apps_env; FX_SYSTEMCTL_FAIL_START=dxberry-screen@wsjtx-radio1.service; DXB_SESSION_WAIT_S=0
  dxb_update_apply_app wsjtx > "$TEST_TMP/out" 2>&1; assert_eq "$?" "8"
  assert_contains "$(cat "$TEST_TMP/out")" "WSJT-X did not start again on radio1"
  unset FX_SYSTEMCTL_FAIL_START DXB_SESSION_WAIT_S
}
test_update_app_exit_6_starts_the_sessions_again_when_nothing_was_replaced() {
  up_env; up_apps_env
  rm -f "$TEST_TMP/http/wsjtx-3.0.3-linux-aarch64.deb"     # the download fails
  dxb_update_apply_app wsjtx > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl stop dxberry-screen@wsjtx-radio1.service"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl --no-block start dxberry-screen@wsjtx-radio1.service"
  assert_eq "$(cat "$TEST_TMP/active")" "dxberry-screen@wsjtx-radio1.service"
}
test_update_app_counts_a_starting_session_as_running() {
  up_env; up_apps_env
  ( systemctl() {
      if [[ $1 == is-active && ${*: -1} == dxberry-screen@wsjtx-radio2.service ]]; then echo activating; return 3; fi
      fx_systemctl "$@"
    }
    DXB_SYSTEMCTL=systemctl DXB_SESSION_WAIT_S=0
    dxb_update_apply_app wsjtx > /dev/null 2>&1 )
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl stop dxberry-screen@wsjtx-radio2.service"
}
test_update_app_refuses_graywolf() {
  up_env; up_apps_env
  dxb_update_apply_app graywolf > "$TEST_TMP/out" 2>&1; assert_eq "$?" "6"
  assert_contains "$(cat "$TEST_TMP/out")" "Graywolf"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "systemctl stop"
}
test_update_check_reports_installed_programs() {
  up_env; up_apps_env
  assert_eq "$(dxb_update_check refresh | jq -c '.apps.wsjtx')" '{"installed":"3.0.2","latest":"3.0.3","source":"upstream","update":true}'
  assert_eq "$(dxb_update_check refresh | jq -c '.apps | has("graywolf")')" "false"
  assert_eq "$(dxb_update_check refresh | jq -c '.apps | keys')" '["wsjtx"]'
  # the cached answer carries them too
  assert_eq "$(dxb_update_check | jq -c '[.cached, .apps.wsjtx.latest]')" '[true,"3.0.3"]'
}
test_update_check_debian_programs_use_the_apt_candidate() {
  up_env; up_apps_env
  AP_INSTALLED="wsjtx=3.0.3 fldigi=4.1.0"; AP_CANDIDATE=4.2.0
  assert_eq "$(dxb_update_check refresh | jq -c '.apps.fldigi')" '{"installed":"4.1.0","latest":"4.2.0","source":"debian","update":true}'
  assert_eq "$(dxb_update_check refresh | jq -c '.apps.wsjtx.update')" 'false'
  AP_CANDIDATE=4.1.0
  assert_eq "$(dxb_update_check refresh | jq -c '.apps.fldigi.update')" 'false'
  # the check does not run apt-get update itself for them (the system part already has)
  : > "$TEST_TMP/calls"; dxb_update_check refresh > /dev/null
  assert_eq "$(grep -c 'apt-get update' "$TEST_TMP/calls")" "1"
}
test_update_check_a_program_that_cannot_be_read_has_an_error() {
  local now j
  up_env; up_apps_env
  AP_INSTALLED="wsjtx=3.0.2 fldigi=4.1.0"; AP_CANDIDATE=''
  j=$(dxb_update_check refresh)
  assert_contains "$(jq -r '.apps.fldigi.error' <<< "$j")" "fldigi"
  assert_eq "$(jq -r '.apps.wsjtx.update' <<< "$j")" "true"
  # an error in apps keeps the cached answer only for the short time
  now=$(date +%s)
  jq -cn --argjson t "$(( now - 1000 ))" '{version:3, checked_at: $t, graywolf: {update: false}, dxberry: {update: false}, system: {count: 0}, apps: {fldigi: {error: "x"}}}' > "$DXB_UPDATE_CACHE"
  assert_eq "$(dxb_update_check | jq -r '.cached')" "false"
  jq -cn --argjson t "$(( now - 1000 ))" '{version:3, checked_at: $t, graywolf: {update: false}, dxberry: {update: false}, system: {count: 0}, apps: {wsjtx: {update: false}}}' > "$DXB_UPDATE_CACHE"
  assert_eq "$(dxb_update_check | jq -r '.cached')" "true"
}
test_update_system_restarts_the_sessions_of_upgraded_debian_programs() {
  up_env; up_apps_env
  DXB_APT_GET=up_apt
  printf 'Inst fldigi [4.1] (4.2 Debian:13/stable [arm64])\nInst bar [2] (3 Debian:13/stable [all])\n' > "$TEST_TMP/apt-sim"
  printf 'dxberry-screen@fldigi-radio1.service\ndxberry-screen@wsjtx-radio1.service\n' > "$TEST_TMP/active"
  assert_ok dxb_update_apply_system > "$TEST_TMP/out"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl stop dxberry-screen@fldigi-radio1.service"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl --no-block start dxberry-screen@fldigi-radio1.service"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "dxberry-screen@wsjtx-radio1.service"
  # one that does not come back is exit 8, named
  FX_SYSTEMCTL_FAIL_START=dxberry-screen@fldigi-radio1.service; DXB_SESSION_WAIT_S=0
  dxb_update_apply_system > "$TEST_TMP/out" 2>&1; assert_eq "$?" "8"
  assert_contains "$(cat "$TEST_TMP/out")" "fldigi did not start again on radio1"
  unset FX_SYSTEMCTL_FAIL_START DXB_SESSION_WAIT_S
}
test_update_system_leaves_programs_that_were_not_upgraded_alone() {
  up_env; up_apps_env
  DXB_APT_GET=up_apt
  printf 'Inst bar [2] (3 Debian:13/stable [all])\n' > "$TEST_TMP/apt-sim"
  echo dxberry-screen@fldigi-radio1.service > "$TEST_TMP/active"
  assert_ok dxb_update_apply_system > "$TEST_TMP/out"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "dxberry-screen@fldigi"
}
test_update_cli_updates_one_program() {
  up_cli_env
  assert_ok up_cli app wsjtx --json
  assert_eq "$(jq -c '[.ok, .kind, .name]' "$TEST_TMP/out")" '[true,"app","wsjtx"]'
  assert_contains "$(cat "$TEST_TMP/calls")" "dxberry-update apply app wsjtx"
  assert_eq "$(jq -r '.kind, .name' "$DXB_UPDATE_JOB_FILE" | tr '\n' ' ')" "app wsjtx "
  up_cli app; assert_eq "$?" "2"
  up_cli app 'Bad Name'; assert_eq "$?" "2"
  up_cli apply app; assert_eq "$?" "2"
  up_cli apply app 'x;y'; assert_eq "$?" "2"
}

test_update_check_compares_an_upstream_deb_without_epoch_and_revision() {
  up_env; up_apps_env
  AP_INSTALLED="wsjtx=3.0.3-1"
  assert_eq "$(dxb_update_check refresh | jq -c '.apps.wsjtx | [.installed, .update]')" '["3.0.3-1",false]'
  AP_INSTALLED="wsjtx=1:3.0.3-1"
  assert_eq "$(dxb_update_check refresh | jq -c '.apps.wsjtx.update')" 'false'
  AP_INSTALLED="wsjtx=1:3.0.2"
  assert_eq "$(dxb_update_check refresh | jq -c '.apps.wsjtx.update')" 'true'
  # a Debian program is compared as dpkg reports both sides
  AP_INSTALLED="wsjtx=3.0.3 fldigi=4.2.06-1+deb13u1"; AP_CANDIDATE=4.2.06-1+deb13u1
  assert_eq "$(dxb_update_check refresh | jq -c '.apps.fldigi.update')" 'false'
}
test_update_app_killed_job_starts_the_stopped_sessions_again() {
  up_env; up_apps_env
  ( dxb_apps_install() { kill -TERM "$BASHPID"; sleep 1; }
    dxb_update_apply_app wsjtx > /dev/null 2>&1 )
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl stop dxberry-screen@wsjtx-radio1.service"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl start dxberry-screen@wsjtx-radio1.service"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "start dxberry-screen@wsjtx-radio2.service"
}
test_update_app_normal_path_leaves_no_trap_behind() {
  up_env; up_apps_env
  ( dxb_update_apply_app wsjtx > /dev/null 2>&1; assert_eq "$(trap -p EXIT TERM INT)" "" )
}

# after the new setup ran, every running program session restarts (an rc2 session still holds the
# card with its own PulseAudio); stopped ones are left alone
up_sc_list() {
  if [[ $1 == show && ${*: -1} == dxberry-radio-reconcile.* ]]; then up_sc "$@"; return; fi
  echo "systemctl $*" >> "$TEST_TMP/calls"
  case $1 in
    list-units) printf 'dxberry-screen@wsjtx-radio1.service loaded active running x\ndxberry-screen@fldigi-radio2.service loaded active running y\ndxberry-screen@pat-radio3.service loaded inactive dead z\n' ;;
    is-active) case ${*: -1} in dxberry-screen@pat-radio3.service) echo inactive; return 3 ;; *) echo active ;; esac ;;
  esac
  return 0
}
test_update_apply_dxberry_restarts_the_running_program_sessions() (
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc3
  dxb_update_set_prereleases on
  up_release_file 0.3.0-rc4
  DXB_SYSTEMCTL=up_sc_list
  : > "$TEST_TMP/calls"
  assert_ok dxb_update_apply_dxberry > "$TEST_TMP/out" 2>&1
  assert_contains "$(cat "$TEST_TMP/out")" "restarting 2 program session(s) for the update"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl restart dxberry-screen@wsjtx-radio1.service"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl restart dxberry-screen@fldigi-radio2.service"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "restart dxberry-screen@pat-radio3.service"
)
test_update_failed_setup_restarts_no_sessions() (
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.3.0-rc3
  dxb_update_set_prereleases on
  up_release_file 0.3.0-rc4
  echo 1 > "$TEST_TMP/provision-rc"
  DXB_SYSTEMCTL=up_sc_list
  : > "$TEST_TMP/calls"
  dxb_update_apply_dxberry > /dev/null 2>&1
  assert_not_contains "$(cat "$TEST_TMP/calls")" "systemctl restart"
)

# A rollback to a tree without the radios' sound servers (rc2) stops them, so the restored tree's
# sessions (a private PulseAudio, or a program on the raw card) find the cards free, and restarts
# the running sessions on the restored runner once its setup has run (also when the setup
# reported failed steps: the stopped servers took those sessions' sound away)
test_update_rollback_to_a_tree_without_sound_servers_stops_them() (
  local stop restart
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.5.0-rc3
  up_tree "$DXB_OPT.prev" 0.5.0-rc2
  : > "$DXB_OPT/bin/dxberryd"; : > "$DXB_OPT.prev/bin/dxberryd"
  rm -f "$DXB_OPT.prev/bin/dxberry-audio"
  DXB_SYSTEMCTL=up_sc_list
  : > "$TEST_TMP/calls"
  assert_ok dxb_update_apply_rollback > "$TEST_TMP/out" 2>&1
  stop=$(grep -nxF 'systemctl stop dxberry-audio@*' "$TEST_TMP/calls" | head -1 | cut -d: -f1)
  restart=$(grep -nxF 'systemctl restart dxberry-screen@wsjtx-radio1.service' "$TEST_TMP/calls" | head -1 | cut -d: -f1)
  if [[ -z $stop || -z $restart ]] || (( stop > restart )); then _fail "the servers must stop (call ${stop:-none}) before the sessions restart (call ${restart:-none})"; fi
  assert_contains "$(cat "$TEST_TMP/provision-ran")" "LIB=$DXB_OPT/lib"
  echo 1 > "$TEST_TMP/provision-rc"
  rm -rf "$DXB_OPT" "$DXB_OPT.prev"
  up_tree "$DXB_OPT" 0.5.0-rc3; up_tree "$DXB_OPT.prev" 0.5.0-rc2
  : > "$DXB_OPT/bin/dxberryd"; : > "$DXB_OPT.prev/bin/dxberryd"
  rm -f "$DXB_OPT.prev/bin/dxberry-audio"
  : > "$TEST_TMP/calls"
  dxb_update_apply_rollback > /dev/null 2>&1; assert_eq "$?" "8"
  assert_contains "$(cat "$TEST_TMP/calls")" "systemctl restart dxberry-screen@wsjtx-radio1.service"
)

# between two trees that both have them, a rollback leaves the servers and the sessions alone
test_update_rollback_between_trees_with_sound_servers_leaves_them() (
  up_env; up_provision_stub
  up_tree "$DXB_OPT" 0.5.0-rc4
  up_tree "$DXB_OPT.prev" 0.5.0-rc3
  : > "$DXB_OPT/bin/dxberryd"; : > "$DXB_OPT.prev/bin/dxberryd"
  DXB_SYSTEMCTL=up_sc_list
  : > "$TEST_TMP/calls"
  assert_ok dxb_update_apply_rollback > /dev/null 2>&1
  assert_not_contains "$(cat "$TEST_TMP/calls")" "dxberry-audio"
  assert_not_contains "$(cat "$TEST_TMP/calls")" "restart dxberry-screen@"
)
