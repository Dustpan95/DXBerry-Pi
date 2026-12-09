#!/bin/bash
# shellcheck shell=bash
app_freedv_kind() { echo radio; }
app_freedv_session() { echo yes; }
app_freedv_label() { echo FreeDV; }
app_freedv_multi() { echo yes; }
app_freedv_audio() { echo pulse; }
app_freedv_screen() { echo yes; }
app_freedv_needs_service_restart() { echo no; }
app_freedv_installed() { dxb_apps_installed freedv; }
app_freedv_version() { dxb_apps_version freedv; }
app_freedv_unit() { dxb_app_session_unit freedv "$1"; }
app_freedv_unwire() { return 0; }
app_freedv_settings_file() { printf '%s/.config/dxberry-freedv/%s/voice.conf\n' "$DXB_APPS_HOME" "$1"; }
app_freedv_command() { printf '%s\n' "${DXB_OPT:-/opt/dxberry}/bin/dxberry-freedv-session"; }

_dxb_freedv_set() {
  local rc=0
  dxb_ini_set "$@" || rc=$?
  (( rc <= 1 ))
}

app_freedv_firstfill() {
  local f station
  f=$(app_freedv_settings_file "$1")
  station=$(dxb_apps_station) || return 6
  mkdir -p "${f%/*}" || return 6
  _dxb_freedv_set "$f" Reporting Callsign "$(jq -r '.call // ""' <<< "$station")" &&
    _dxb_freedv_set "$f" Reporting GridSquare "$(jq -r '.grid // ""' <<< "$station")" &&
    _dxb_freedv_set "$f" Rig EnableSpacebarForPTT 0
}

app_freedv_wire() {
  local f w
  f=$(app_freedv_settings_file "$1")
  w=$(dxb_apps_wiring "$1") || return 6
  mkdir -p "${f%/*}" || return 6
  _dxb_freedv_set "$f" Hamlib RigNameStr "Hamlib NET rigctl" &&
    _dxb_freedv_set "$f" Hamlib SerialPort "$(jq -r .rigctld <<< "$w")" &&
    _dxb_freedv_set "$f" Hamlib EnableFreqModeChanges 0 &&
    _dxb_freedv_set "$f" Rig UseSerialPTT 0 &&
    _dxb_freedv_set "$f" Rig UseSerialPTTInput 0
}

# Only spare USB audio devices with both capture and playback on device zero.
# Match serial or USB interface against every registered radio before offering a headset.
dxb_freedv_headsets() {
  local scan funcs item kernel card
  scan=$(dxb_radio_scan) || return 6
  funcs=$(jq -c --argjson registry "$DXB_RADIOS" '
    [$registry.radios[] | (.audio,.cat,.hid) | objects] as $reserved |
    .[] | .functions[] | select(.kind=="audio") | . as $f |
    select(all($reserved[]; .path != $f.path and
      ((.serial // "") == "" or .serial != $f.serial or .vidpid != $f.vidpid)))' <<< "$scan") || return 6
  {
    while IFS= read -r item; do
      [[ -n $item ]] || continue
      kernel=$(jq -r .kernel <<< "$item")
      [[ $kernel =~ ^card([0-9]+)$ ]] || continue
      local idx=${BASH_REMATCH[1]}
      [[ -e ${DXB_SND_DEV:-/dev/snd}/pcmC${idx}D0c && -e ${DXB_SND_DEV:-/dev/snd}/pcmC${idx}D0p ]] || continue
      card=$(dxb_radio_alsa_id "$kernel")
      [[ $card =~ ^[a-zA-Z0-9_]+$ ]] || continue
      jq -c --arg card "$card" '{key:([.vidpid,.serial,.path]|@base64),label:(.product // ""),path,card:$card}' <<< "$item"
    done <<< "$funcs"
  } | jq -sc .
}

dxb_freedv_headset_choice() {
  local file="$DXB_STATE_DIR/freedv/$1"
  if [[ -f $file ]]; then cat "$file"; fi
}

dxb_freedv_resolve_headset() {
  local key options
  key=$(dxb_freedv_headset_choice "$1") || return 6
  [[ -n $key ]] || return 0
  options=$(dxb_freedv_headsets) || return 6
  jq -er --arg k "$key" '.[] | select(.key==$k) | .card' <<< "$options" ||
    { echo 'The selected operator headset is absent or assigned to a radio. Reconnect it or change the headset in Programs.' >&2; return 6; }
}
