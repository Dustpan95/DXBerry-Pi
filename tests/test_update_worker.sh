#!/usr/bin/env bash
# Package-manager replies are fixtures; no package is installed.
# shellcheck disable=SC2030,SC2031,SC2317

test_update_worker_refuses_partial_repository_failure_before_simulation_or_upgrade() (
  up_env
  up_apt() {
    echo "apt-get $*" >> "$TEST_TMP/calls"
    if [[ " $* " == *' update '* && $* == *APT::Update::Error-Mode=any* ]]; then return 100; fi
    if [[ " $* " == *' -s '* ]]; then cat "$TEST_TMP/apt-sim"; fi
    return 0
  }
  dxb_update_apply_system > "$TEST_TMP/out" 2>&1
  assert_eq "$?" 6
  assert_contains "$(cat "$TEST_TMP/out")" 'apt-get update failed'
  assert_not_contains "$(cat "$TEST_TMP/calls")" 'apt-get -s'
  assert_not_contains "$(cat "$TEST_TMP/calls")" 'apt-get -y'
  [[ ! -e $DXB_REBOOT_FLAG ]] || _fail 'failed preparation wrote a reboot flag'
)

test_update_worker_refuses_failed_simulation_even_with_partial_package_output() (
  up_env
  up_apt() {
    echo "apt-get $*" >> "$TEST_TMP/calls"
    if [[ " $* " == *' -s '* ]]; then
      printf 'Inst linux-image-fixture [1] (2 Debian:13/stable [arm64])\n'
      return 100
    fi
    return 0
  }
  _dxb_update_restart_upgraded_programs() { echo restart >> "$TEST_TMP/calls"; }
  # The worker must handle failure itself, independent of its caller's pipefail.
  set +o pipefail
  dxb_update_apply_system > "$TEST_TMP/out" 2>&1
  assert_eq "$?" 6
  assert_contains "$(cat "$TEST_TMP/out")" 'apt-get could not simulate an upgrade'
  assert_not_contains "$(cat "$TEST_TMP/calls")" 'apt-get -y'
  assert_not_contains "$(cat "$TEST_TMP/calls")" restart
  [[ ! -e $DXB_REBOOT_FLAG ]] || _fail 'failed simulation wrote a reboot flag'
)

dietpi_fixture() {
  up_env
  mkdir -p "$DXB_DIETPI_DIR"
  echo 2 > "$DXB_DIETPI_DIR/.install_stage"
  touch "$DXB_DIETPI_DIR/.version"
  echo 10.7.2 > "$DXB_DIETPI_DIR/current"
  cat > "$DXB_DIETPI_DIR/dietpi-update" <<'SH'
#!/bin/bash
set -eu
cd "$(dirname "$0")"
echo "$1" >> calls
[[ $G_INTERACTIVE == 0 ]]
if [[ $1 == 2 ]]; then
  [[ ! -f offline ]] || exit 0  # native tool can return success on network errors
  echo "[ INFO ] DietPi-Update | Current version : v$(cat current)"
  echo "[ INFO ] DietPi-Update | Latest version  : v10.9.3"
elif [[ $1 == 1 ]]; then
  [[ $DEBIAN_FRONTEND == noninteractive ]]
  [[ ! -f failed ]] || exit 1
  [[ -f partial ]] || { echo 10.9.3 > current; : > .version; }
else exit 2; fi
SH
  chmod +x "$DXB_DIETPI_DIR/dietpi-update"
}

test_system_update_installs_and_verifies_dietpi_without_debian_updates() (
  dietpi_fixture
  : > "$TEST_TMP/apt-sim"
  local check
  check=$(dxb_update_check refresh)
  assert_eq "$(jq -c '[.system.count,.dietpi.installed,.dietpi.latest,.dietpi.update]' <<< "$check")" '[0,"10.7.2","10.9.3",true]'
  assert_ok dxb_update_apply_system > "$TEST_TMP/out"
  assert_file_contains "$TEST_TMP/out" 'Verified DietPi 10.9.3'
  assert_ok dxb_update_apply_system > "$TEST_TMP/out"
  assert_eq "$(grep -cx 1 "$DXB_DIETPI_DIR/calls")" 1
)

test_system_update_dietpi_partial_failure_and_retry() (
  dietpi_fixture
  touch "$DXB_DIETPI_DIR/partial"
  dxb_update_apply_system > "$TEST_TMP/out" 2>&1; assert_eq "$?" 8
  assert_file_contains "$TEST_TMP/out" 'DietPi could not complete or verify'
  rm "$DXB_DIETPI_DIR/partial"
  assert_ok dxb_update_apply_system > "$TEST_TMP/out"
  touch "$DXB_DIETPI_DIR/offline"
  assert_eq "$(dxb_update_check refresh | jq -r '.dietpi.error | type')" string
  assert_fails dxb_update_dietpi check
)

test_system_update_offers_dietpi_live_patches_and_defers_first_boot() (
  dietpi_fixture
  echo 10.9.3 > "$DXB_DIETPI_DIR/current"
  echo "G_LIVE_PATCH_STATUS[0]='not applied'" > "$DXB_DIETPI_DIR/.version"
  assert_eq "$(dxb_update_dietpi check | jq -c '[.patches,.update]')" '[true,true]'
  assert_ok dxb_update_dietpi apply > /dev/null
  assert_eq "$(dxb_update_dietpi check | jq -r .update)" false
  echo 1 > "$DXB_DIETPI_DIR/.install_stage"
  assert_fails dxb_update_dietpi apply
)

test_system_update_restores_console_after_dietpi_stops_nginx_and_fails() (
  dietpi_fixture
  touch "$DXB_DIETPI_DIR/failed"
  up_sc() {
    if [[ ${*: -1} == nginx.service ]]; then
      if [[ $1 == start ]]; then echo restored > "$TEST_TMP/web"; return 0; fi
      ! grep -qx 1 "$DXB_DIETPI_DIR/calls" || [[ -f $TEST_TMP/web ]]
    else
      return 1
    fi
  }
  assert_fails dxb_update_dietpi apply > /dev/null
  assert_file_contains "$TEST_TMP/web" restored
)
