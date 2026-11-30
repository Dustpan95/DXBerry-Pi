#!/bin/bash
test_automation_orders_program_and_power_under_the_owner_check() (
  # shellcheck source=provision/bin/dxberry-radio
  source "$DXB_ROOT/provision/bin/dxberry-radio"
  JSON=1
  local calls=$TEST_TMP/automation-calls power_state=on stopped=inactive rec='{"owner":"wsjtz"}'
  cmd_power() { echo "power $2" >> "$calls"; jq -cn --arg v "$power_state" '{state:$v}'; }
  dxb_radio_scan_cache() { :; }
  dxb_radio_present() { return 0; }
  dxb_app_session_start() { echo start >> "$calls"; }
  dxb_app_session_stop() { echo stop >> "$calls"; }
  systemctl() { case $1 in show) echo "$stopped";; is-enabled) return 1;; esac; }
  : > "$calls"
  assert_ok cmd_automate rig power_on_start "$rec"
  assert_eq "$(cat "$calls")" $'power on\nstart'
  : > "$calls"; power_state=off
  assert_ok cmd_automate rig stop_power_off "$rec"
  assert_eq "$(cat "$calls")" $'stop\npower off'
  : > "$calls"; stopped=active
  if cmd_automate rig stop_power_off "$rec"; then _fail "accepted a failed shutdown"; fi
  assert_eq "$(cat "$calls")" "stop"
  : > "$calls"; power_state=unknown
  if cmd_automate rig power_on_start "$rec"; then _fail "accepted unconfirmed power"; fi
  assert_eq "$(cat "$calls")" "power on"
  : > "$calls"
  if cmd_automate rig stop '{"owner":"wsjtx"}'; then _fail "stopped another program"; fi
  assert_eq "$(cat "$calls")" ""
)
