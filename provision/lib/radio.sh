#!/bin/bash
# shellcheck shell=bash
# Radio plumbing: discovery, the radio record, derived state, ownership. Spec: docs/design/2026-09-09-radio-plumbing.md

: "${DXB_SYSFS_ROOT:=/sys}"
: "${DXB_AMIXER:=amixer}"
: "${DXB_ALSACTL:=alsactl}"
: "${DXB_SHARE:=/opt/dxberry/share}"
: "${DXB_RADIO_PROFILES:=$DXB_SHARE/radio-profiles.tsv}"
: "${DXB_RADIOS_FILE:=$DXB_STATE_DIR/radios.json}"
: "${DXB_RUN_DIR:=/run/dxberry}"
# DXB_SCREENS_DIR (default $DXB_RUN_DIR/screens) holds the sessions' runtime files, among them the
# <app>-<radio>.waiting markers apply leaves for a session it stopped because its radio was
# unplugged. Worked out when used (_dxb_screens_dir), so a DXB_RUN_DIR set later still counts.
: "${DXB_RADIOS_STATE:=$DXB_RUN_DIR/radios-state.json}"
# the wiring marks ({"NAME": "hash the owner was last wired with"}) live next to the record, not
# in the /run mirror: a mark that vanished at every boot made the boot-time hotplug apply re-wire
# every owned radio before its owner's unit was up, and fail
: "${DXB_WIRED_FILE:=$DXB_STATE_DIR/wired.json}"
# DXB_SYS_SOUND (default $DXB_SYSFS_ROOT/class/sound) and DXB_USB_DRIVER_DIR (default $DXB_SYSFS_ROOT/bus/usb/drivers/usb)
# are worked out where used, so a DXB_SYSFS_ROOT set later still counts
: "${DXB_DEV_SND:=/dev/snd}"
: "${DXB_FUSER:=fuser}"
: "${DXB_PS:=ps}"
: "${DXB_SLEEP:=sleep}"
: "${DXB_READLINK:=readlink}"
: "${DXB_FLOCK:=flock}"
: "${DXB_RADIO_APPLY_LOCK_WAIT:=180}"
# DXB_SYS_WRITE FILE VALUE writes VALUE into a sysfs file (the tests swap it to see or fail the write)
: "${DXB_SYS_WRITE:=_dxb_radio_sys_write}"
: "${DXB_APPS_DIR:=${DXB_LIB:-/opt/dxberry/lib}/apps}"
: "${DXB_DIETPI_TXT:=/boot/dietpi.txt}"
# DXB_RADIO_SCAN / DXB_RADIOS are the module's public interface state, filled by
# dxb_radio_scan_cache and (in a later task) dxb_radio_load - read by other modules, not this one.
# shellcheck disable=SC2034
DXB_RADIO_SCAN='[]'
# shellcheck disable=SC2034
DXB_RADIOS=''

# ---- profiles ------------------------------------------------------------------------------
dxb_radio_profiles_json() {
  [[ -f $DXB_RADIO_PROFILES ]] || { echo '[]'; return 0; }
  awk -F'\t' '
    /^[[:blank:]]*#/ || NF < 7 { next }
    { printf "%s{\"vidpid\":\"%s\",\"name\":\"%s\",\"ptt\":\"%s\",\"ptt_type\":\"%s\",\"cat\":\"%s\",\"model\":%d,\"baud\":%d}", (n++ ? "," : "["), $1, $2, $3, $4, $5, $6, $7 }
    END { print (n ? "]" : "[]") }' "$DXB_RADIO_PROFILES"
}

# ---- scanner -------------------------------------------------------------------------------
_dxb_radio_attr() { local v=''; [[ -f $1/$2 ]] && read -r v < "$1/$2"; printf '%s' "$v"; }

# _dxb_radio_usb_ctx RESOLVED_SYSFS_PATH: prints "IFACE_PORT DEV_PORT DEVDIR" for the USB interface
# and device the node hangs off (udev ID_PATH style: 1-1.3:1.0 -> usb-0:1.3:1.0), or returns 1.
_dxb_radio_usb_ctx() {
  local acc='' comp iface='' dev='' devdir='' rest=$1
  while [[ -n $rest ]]; do
    comp=${rest%%/*}
    if [[ $rest == */* ]]; then rest=${rest#*/}; else rest=''; fi
    [[ -n $comp ]] || continue
    acc="$acc/$comp"
    if [[ $comp =~ ^[0-9]+-[0-9.]+:[0-9]+\.[0-9]+$ ]]; then iface=$comp
    elif [[ $comp =~ ^[0-9]+-[0-9.]+$ ]]; then dev=$comp; devdir=$acc; fi
  done
  [[ -n $iface && -n $dev ]] || return 1
  printf '%s %s %s\n' "usb-0:${iface#*-}" "usb-0:${dev#*-}" "$devdir"
}

# dxb_radio_scan: JSON array of USB candidates grouped by device port (spec section 5.1).
dxb_radio_scan() {
  local d real kernel kind ifport devport devdir funcs='[]'
  for d in "$DXB_SYSFS_ROOT"/class/sound/card* "$DXB_SYSFS_ROOT"/class/tty/ttyUSB* "$DXB_SYSFS_ROOT"/class/tty/ttyACM* "$DXB_SYSFS_ROOT"/class/hidraw/hidraw*; do
    [[ -e $d ]] || continue
    kernel=${d##*/}
    case $d in */class/sound/*) kind=audio ;; */class/tty/*) kind=serial ;; *) kind=hid ;; esac
    real=$(readlink -f "$d") || continue
    read -r ifport devport devdir < <(_dxb_radio_usb_ctx "$real") || continue
    [[ -n ${ifport:-} ]] || continue
    funcs=$(jq -c --arg kind "$kind" --arg kernel "$kernel" --arg path "$ifport" --arg dev "$devport" \
      --arg vid "$(_dxb_radio_attr "$devdir" idVendor)" --arg pid "$(_dxb_radio_attr "$devdir" idProduct)" \
      --arg serial "$(_dxb_radio_attr "$devdir" serial)" --arg product "$(_dxb_radio_attr "$devdir" product)" \
      '. + [{kind: $kind, kernel: $kernel, path: $path, dev: $dev, vidpid: ($vid + ":" + $pid), serial: $serial, product: $product}]' <<< "$funcs")
  done
  jq -c --argjson profiles "$(dxb_radio_profiles_json)" '
    group_by(.dev) | sort_by(.[0].dev) | to_entries | map(
      .value as $f
      | ($f | (if any(.kind == "audio") then . else map(select(.kind != "hid")) end) | sort_by(.path) | map(del(.dev))) as $fn
      | ($fn | map(select(.kind == "audio")) | .[0].vidpid // "") as $a
      | ($fn | map(select(.kind == "serial")) | .[0].vidpid // "") as $s
      | (($profiles | map(select(.vidpid == $a)) | .[0]) // ($profiles | map(select(.vidpid == $s)) | .[0]) // null) as $p
      | {index: (.key + 1), port: $f[0].dev,
         profile: ($p.vidpid // "generic"),
         name: ($p.name // (if $a != "" then "Unknown USB audio device" else "Unknown USB serial device" end)),
         defaults: (if $p then ($p | {ptt, ptt_type, cat, model, baud})
                    else {ptt: (if $s != "" then "rigctld" else "vox" end), ptt_type: "NONE", cat: (if $s != "" then "same" else "none" end), model: 1, baud: 0} end),
         functions: $fn})
    | map(select(.functions | length > 0))' <<< "$funcs"
}
# shellcheck disable=SC2034
dxb_radio_scan_cache() { DXB_RADIO_SCAN=$(dxb_radio_scan) || DXB_RADIO_SCAN='[]'; }

# dxb_radio_unpinned: the scan's candidates none of whose functions a radio pins yet - what the
# console lists as "plugged in, not set up". Needs DXB_RADIOS loaded and DXB_RADIO_SCAN filled.
dxb_radio_unpinned() {
  jq -c --argjson r "$DXB_RADIOS" '
    [$r.radios[] | (.audio, .cat, .hid, .ptt_serial) | select(. != null)] as $pins
    | map(select(any(.functions[]; . as $f | any($pins[];
        .path == $f.path
        and ((has("vidpid") | not) or .vidpid == $f.vidpid)
        and ((has("serial") | not) or .serial == $f.serial))) | not))' <<< "$DXB_RADIO_SCAN"
}

# ---- record --------------------------------------------------------------------------------
DXB_RADIO_NAME_RE='^[a-z][a-z0-9]{0,11}$'
# a function's USB port path as scan prints it (udev ID_PATH style): usb-0:1.3:1.0
DXB_RADIO_PATH_RE='^usb-[0-9]+:[0-9.]+:[0-9]+\.[0-9]+$'
dxb_radio_empty_record() { printf '{"version":1,"radios":{},"gps":{"device":"auto","baud":9600,"pps":""}}\n'; }

dxb_radio_load() {
  if [[ -f $DXB_RADIOS_FILE ]]; then
    DXB_RADIOS=$(jq -c . "$DXB_RADIOS_FILE" 2> /dev/null) || { dxb_error "$DXB_RADIOS_FILE is not valid JSON"; return 6; }
  else
    DXB_RADIOS=$(dxb_radio_empty_record)
  fi
}

# dxb_radio_validate JSON: 0 valid, 2 invalid (reasons on stderr).
dxb_radio_validate() {
  local errs
  errs=$(jq -r '
    def bad(m): "  " + m;
    [ (if .version != 1 then bad("version must be 1") else empty end),
      (.radios | to_entries[] | .key as $n | .value as $r |
        (if ($n | test("^[a-z][a-z0-9]{0,11}$") | not) then bad("bad radio name " + $n) else empty end),
        (if ($r.ptt.method as $m | ["rigctld","cm108","gpio","vox","digirig_tone","none"] | index($m)) == null then bad($n + ": bad ptt method") else empty end),
        (if ($r.rig.ptt_type as $t | ["RIG","RTS","DTR","NONE"] | index($t)) == null then bad($n + ": bad ptt_type") else empty end),
        (if (($r.aprs_capture // "direct") as $m | ["direct","buffered"] | index($m)) == null then bad($n + ": choose direct or buffered for APRS capture") else empty end),
        (if (($r.browser_audio // "talk") as $m | ["listen","talk"] | index($m)) == null then bad($n + ": choose listen or talk for browser audio") else empty end),
        (if (($r.varac_modem // "manual") as $m | ["auto","receive","manual"] | index($m)) == null then bad($n + ": bad VarAC modem") else empty end),
        (if ($r.wiring as $w | ["full","names"] | index($w)) == null then bad($n + ": bad wiring") else empty end),
        (if ($r.rig.control // "hamlib") as $c | ["hamlib","flrig"] | index($c) == null then bad($n + ": bad rig control") else empty end),
        (if ($r.rig.model | type) != "number" or $r.rig.model < 1 then bad($n + ": bad model") else empty end),
        (if ($r.rigctld_port | type) != "number" or $r.rigctld_port < 4532 or ($r.rigctld_port % 2) != 0 then bad($n + ": bad port") else empty end),
        (if ($r.owner | type) != "string" then bad($n + ": bad owner") else empty end),
        (if (($r.label | type) == "string" and ($r.label | length) <= 40 and ($r.label | test("^[ -~]*$"))) then empty else bad($n + ": bad label") end),
        (["audio","cat","hid","ptt_serial"][] as $k | if ($r[$k] != null) and (($r[$k].path // "") == "") then bad($n + ": pin " + $k + " has no path") else empty end),
        (if (["audio","cat","hid","ptt_serial"] | map($r[.]) | map(select(. != null)) | length) == 0 then bad($n + ": needs at least one pinned function") else empty end)
      ),
      (if ([.radios[].rigctld_port] | unique | length) != ([.radios[].rigctld_port] | length) then bad("duplicate rigctld ports") else empty end)
    ] | .[]' <<< "$1" 2>&1)
  [[ -z $errs ]] && return 0
  dxb_error "invalid radio record:"; printf '%s\n' "$errs" >&2
  return 2
}

dxb_radio_save() {
  local j
  j=$(jq -S . <<< "$1" 2> /dev/null) || return 2
  dxb_radio_validate "$j" || return 2
  # Publication cannot change the desired record while apply derives live
  # state from it. Release this short phase before a caller starts/waits for
  # services: their hotplug prerequisite may need the same apply gate.
  _dxb_radio_with_apply_lock _dxb_radio_publish "$j"
}

_dxb_radio_publish() {
  local j=$1
  dxb_program_generation_advance || return 6
  mkdir -p "$(dirname "$DXB_RADIOS_FILE")" 2> /dev/null
  dxb_write_if_changed "$DXB_RADIOS_FILE" "$j" 600
  [[ -f $DXB_RADIOS_FILE && $(< "$DXB_RADIOS_FILE") == "$j" ]] || { dxb_error "could not write $DXB_RADIOS_FILE"; return 6; }
  DXB_RADIOS=$(jq -c . <<< "$j")
}

dxb_radio_names() { jq -r '.radios | keys[]' <<< "$DXB_RADIOS"; }
dxb_radio_get() { jq -ce --arg n "$1" '.radios[$n] // empty' <<< "$DXB_RADIOS" || { dxb_error "no such radio: $1"; return 3; }; }
dxb_radio_alloc_port() { jq -r '[.radios[].rigctld_port] as $u | [range(4532; 4600; 2)] | map(select(. as $p | $u | index($p) | not)) | .[0]' <<< "$DXB_RADIOS"; }

# _dxb_radio_pin SELECTOR KIND: resolves a selector against DXB_RADIO_SCAN to a pin object; "none" -> null.
# A selector is "N" / "N:K" (scan index, Kth function of KIND) or a function's port path as scan
# prints it (usb-0:1.3:1.0) - a path still names the same function after a hotplug renumbers the
# scan. 0 ok, 2 bad selector, 4 no function of KIND is plugged in at that path.
_dxb_radio_pin() {
  local sel=$1 kind=$2 n k
  [[ $sel == none || -z $sel ]] && { echo null; return 0; }
  if [[ $sel =~ $DXB_RADIO_PATH_RE ]]; then
    jq -ce --arg p "$sel" --arg kind "$kind" \
      '[.[].functions[] | select(.path == $p and .kind == $kind)] | .[0] // empty | {path, vidpid, serial}' <<< "$DXB_RADIO_SCAN" \
      || { dxb_error "no $kind function is plugged in at $sel"; return 4; }
    return 0
  fi
  [[ $sel =~ ^([0-9]+)(:([0-9]+))?$ ]] || { dxb_error "bad candidate selector '$sel' (use N, N:K or a port path such as usb-0:1.3:1.0)"; return 2; }
  n=${BASH_REMATCH[1]}; k=${BASH_REMATCH[3]:-1}
  (( k >= 1 )) || { dxb_error "bad candidate selector '$sel' (K must be >= 1)"; return 2; }
  jq -ce --argjson n "$n" --argjson k "$k" --arg kind "$kind" \
    '(.[] | select(.index == $n) | .functions | map(select(.kind == $kind)) | .[$k - 1]) // empty | {path, vidpid, serial}' <<< "$DXB_RADIO_SCAN" \
    || { dxb_error "candidate $sel has no $kind function"; return 2; }
}

# _dxb_radio_cand_index SELECTOR: the scan index of the candidate a selector points at (N, N:K or
# a function's port path); empty when no candidate holds that path.
_dxb_radio_cand_index() {
  if [[ $1 =~ ^([0-9]+)(:[0-9]+)?$ ]]; then printf '%s\n' "${BASH_REMATCH[1]}"; return 0; fi
  jq -r --arg p "$1" '[.[] | select(any(.functions[]; .path == $p)) | .index] | .[0] // empty' <<< "$DXB_RADIO_SCAN"
}

# _dxb_radio_build OPTS BASE: merge OPTS (candidate selectors + overrides) into BASE (an existing radio or {}).
_dxb_radio_build() {
  local opts=$1 base=$2 k sel pin cand defaults='{}' r old_type new_type old_model
  r=$base
  for k in audio cat hid ptt_serial; do
    sel=$(jq -r --arg k "$k" '.[$k] // empty' <<< "$opts")
    [[ -n $sel ]] || continue
    pin=$(_dxb_radio_pin "$sel" "$( [[ $k == audio ]] && echo audio || { [[ $k == hid ]] && echo hid || echo serial; } )") || return $?
    r=$(jq -c --arg k "$k" --argjson p "$pin" '.[$k] = $p' <<< "$r")
  done
  # profile defaults come from the audio candidate, else the cat candidate, only when creating
  if [[ $(jq -r '.profile // empty' <<< "$r") == "" ]]; then
    # the profile candidate is the audio selector unless it is absent or "none", then the cat selector
    cand=$(jq -r 'if (.audio // "none") != "none" then .audio else (.cat // empty) end' <<< "$opts")
    [[ $cand == none ]] && cand=''
    [[ -n $cand ]] && cand=$(_dxb_radio_cand_index "$cand")
    if [[ -n $cand ]]; then
      defaults=$(jq -c --argjson n "$cand" '.[] | select(.index == $n) | {profile: .profile, defaults: .defaults}' <<< "$DXB_RADIO_SCAN")
    fi
    [[ -n $defaults ]] || defaults='{}'
    r=$(jq -c --argjson d "$defaults" '
      ($d.defaults // {ptt: "vox", ptt_type: "NONE", model: 1, baud: 0}) as $df
      | {label: "", profile: ($d.profile // "generic"), audio: null, cat: null, hid: null, ptt_serial: null,
         ptt: {method: $df.ptt, gpio_line: null}, rig: {model: $df.model, baud: $df.baud, ptt_type: $df.ptt_type},
         wiring: "full", varac_modem: "auto", owner: ""} + .' <<< "$r")
    # the DigiRig hid pin is implied by the audio candidate when the operator did not choose one
    if [[ $(jq -r '.hid' <<< "$r") == null ]]; then
      cand=$(jq -r '.audio // empty' <<< "$opts")
      [[ $cand == none ]] && cand=''
      [[ -n $cand ]] && cand=$(_dxb_radio_cand_index "$cand")
      [[ -n $cand ]] && pin=$(_dxb_radio_pin "$cand" hid 2> /dev/null) && r=$(jq -c --argjson p "$pin" '.hid = $p' <<< "$r")
    fi
  fi
  r=$(jq -c --argjson o "$opts" '
    . + (if $o.label != null then {label: $o.label} else {} end)
      + (if $o.aprs_capture != null then {aprs_capture: $o.aprs_capture} else {} end)
      + (if $o.browser_audio != null then {browser_audio: $o.browser_audio} else {} end)
      + (if $o.varac_modem != null then {varac_modem: $o.varac_modem} else {} end)
      + (if $o.wiring != null then {wiring: $o.wiring} else {} end)
    | .ptt.method = ($o.ptt // .ptt.method) | .ptt.gpio_line = (if $o.gpio_line != null then $o.gpio_line else .ptt.gpio_line end)
    | .rig.model = ($o.model // .rig.model) | .rig.baud = ($o.baud // .rig.baud) | .rig.ptt_type = ($o.ptt_type // .rig.ptt_type)
    | if $o.rig_control == "hamlib" then del(.rig.control) elif $o.rig_control != null then .rig.control = $o.rig_control else . end' <<< "$r")
  # rigctld's ptt_type must not point at a serial line or CAT socket that has no pin behind it
  old_type=$(jq -r '.rig.ptt_type' <<< "$r")
  r=$(jq -c '
    if .cat == null and .rig.ptt_type == "RIG" then .rig.ptt_type = "NONE"
    elif .cat == null and .ptt_serial == null and (.rig.ptt_type == "RTS" or .rig.ptt_type == "DTR") then .rig.ptt_type = "NONE"
    else . end' <<< "$r")
  new_type=$(jq -r '.rig.ptt_type' <<< "$r")
  [[ $old_type == "$new_type" ]] || dxb_warn "radio: ptt_type $old_type needs a serial pin; set to NONE (pin --cat or --ptt-serial, then --ptt-type $old_type)"
  # a radio with no CAT pin has no rig to drive: hamlib's dummy model keeps PTT and the NET
  # rigctl interface uniform for every application (spec section 7.3)
  old_model=$(jq -r '.rig.model' <<< "$r")
  r=$(jq -c 'if .cat == null then .rig.model = 1 else . end' <<< "$r")
  [[ $old_model == $(jq -r '.rig.model' <<< "$r") ]] \
    || dxb_warn "radio: model $old_model needs a CAT pin; using the dummy model 1 (pin --cat, then --model $old_model)"
  printf '%s\n' "$r"
}

dxb_radio_add() {
  local name=$1 opts=$2 radio
  [[ $name =~ $DXB_RADIO_NAME_RE ]] || { dxb_error "radio name must match $DXB_RADIO_NAME_RE"; return 2; }
  jq -e --arg n "$name" '.radios[$n]' <<< "$DXB_RADIOS" > /dev/null 2>&1 && { dxb_error "radio $name already exists"; return 2; }
  jq -e 'type == "object"' <<< "$opts" > /dev/null 2>&1 || { dxb_error "options must be a JSON object"; return 2; }
  radio=$(_dxb_radio_build "$opts" '{}') || return $?
  radio=$(jq -c --argjson p "$(dxb_radio_alloc_port)" '. + {rigctld_port: $p, owner: ""}' <<< "$radio")
  radio=$(_dxb_radio_record_card_id "$name" "$radio")
  dxb_radio_save "$(jq -c --arg n "$name" --argjson r "$radio" '.radios[$n] = $r' <<< "$DXB_RADIOS")" && dxb_info "radio $name added"
}

# _dxb_radio_record_card_id NAME RADIO: RADIO with audio.card_id set to the ALSA id the card has
# right now - read before the udev rules rename it, so remove can put it back. Prints RADIO as it
# is (and says so in the log) when the card is absent or its id cannot be read.
_dxb_radio_record_card_id() {
  local name=$1 radio=$2 path kernel id='' snd=${DXB_SYS_SOUND:-$DXB_SYSFS_ROOT/class/sound}
  path=$(jq -r '.audio.path // empty' <<< "$radio")
  [[ -n $path ]] || { printf '%s\n' "$radio"; return 0; }
  kernel=$(_dxb_radio_kernel_for "$path" audio "$(jq -c .audio <<< "$radio")")
  [[ -n $kernel && -f $snd/$kernel/id ]] && read -r id < "$snd/$kernel/id"
  if [[ -z $id ]]; then
    dxb_info "radio $name: could not read the sound card's id; it will not be restored on remove" >&2
    printf '%s\n' "$radio"; return 0
  fi
  # an id that is some radio's upper-cased name (a card that stayed renamed after a busy remove) is
  # not the card's original id; recording it would write that name back on the next remove
  if jq -e --arg id "$id" --arg n "$name" '$id == ($n | ascii_upcase) or ([.radios | keys[] | ascii_upcase] | index($id)) != null' <<< "$DXB_RADIOS" > /dev/null 2>&1; then
    dxb_info "radio $name: the sound card is already named $id by a radio's rule, so its original id is unknown and will not be restored on remove" >&2
    printf '%s\n' "$radio"; return 0
  fi
  jq -c --arg id "$id" '.audio.card_id = $id' <<< "$radio"
}

dxb_radio_set() {
  local name=$1 opts=$2 cur radio
  cur=$(dxb_radio_get "$name") || return 3
  radio=$(_dxb_radio_build "$opts" "$cur") || return $?
  # a new audio pin is a different card: record its id (before the rules rename it) as add does;
  # an unchanged pin keeps the id recorded when the card was first seen
  if ! jq -e --argjson c "$cur" '(.audio | del(.card_id)) == ($c.audio | del(.card_id))' <<< "$radio" > /dev/null; then
    radio=$(_dxb_radio_record_card_id "$name" "$radio")
  else
    radio=$(jq -c --argjson c "$cur" 'if $c.audio.card_id != null then .audio.card_id = $c.audio.card_id else . end' <<< "$radio")
  fi
  dxb_radio_save "$(jq -c --arg n "$name" --argjson r "$radio" '.radios[$n] = $r' <<< "$DXB_RADIOS")" || return $?
  dxb_info "radio $name updated"
}

dxb_radio_remove() {
  dxb_radio_get "$1" > /dev/null || return 3
  dxb_radio_save "$(jq -c --arg n "$1" 'del(.radios[$n])' <<< "$DXB_RADIOS")" || return $?
  _dxb_radio_unmark_wired "$1" || dxb_warn "radio $1: could not drop its wiring mark from $DXB_WIRED_FILE"
  dxb_info "radio $1 removed"
}

_dxb_radio_sys_write() { printf '%s' "$2" > "$1"; }

# _dxb_radio_card_restore NAME RECORD: run after remove has rewritten and applied the udev rules.
# The kernel keeps a card's id until it is re-enumerated, so a card the removed radio's rule
# renamed would stay NAME. Put the recorded id back: written into the card's sysfs id when nothing
# holds the card, else by unbinding and rebinding its USB device; a held card is left, with a warning.
_dxb_radio_card_restore() {
  local name=$1 rec=$2 want=${1^^} id c cid='' card='' num devs=() pids='' frc real ctx dev comm i found
  local drv=${DXB_USB_DRIVER_DIR:-$DXB_SYSFS_ROOT/bus/usb/drivers/usb} snd=${DXB_SYS_SOUND:-$DXB_SYSFS_ROOT/class/sound}
  id=$(jq -r '.audio.card_id // empty' <<< "$rec" 2> /dev/null)
  [[ -n $id && $id != "$want" ]] || return 0
  for c in "$snd"/card*; do
    [[ -e $c ]] || continue
    cid=''; [[ -f $c/id ]] && read -r cid < "$c/id"
    if [[ $cid == "$want" ]]; then card=$c; break; fi
  done
  [[ -n $card ]] || return 0
  # another card already answers to the wanted id: renaming this one would clash with it
  for c in "$snd"/card*; do
    [[ -e $c && $c != "$card" && -f $c/id ]] || continue
    read -r cid < "$c/id"
    if [[ $cid == "$id" ]]; then
      dxb_warn "another sound card already has the id $id; the sound card keeps the name $want until it is replugged or the Pi restarts"
      return 0
    fi
  done
  num=${card##*/card}
  devs=("$DXB_DEV_SND"/pcmC"${num}"D*)
  [[ -e ${devs[0]} ]] || devs=()
  if (( ${#devs[@]} )); then
    pids=$("$DXB_FUSER" "${devs[@]}" 2> /dev/null); frc=$?
    # fuser: 0 somebody holds a file, 1 nobody does; anything else (missing, errored) is not an answer
    if (( frc > 1 )); then
      dxb_warn "could not check whether the sound card is in use (fuser): leaving its name $want"
      return 0
    fi
    pids=${pids//[^0-9 ]/}
    if (( frc == 0 )) && [[ -n ${pids//[[:space:]]/} ]]; then
      read -r pids _ <<< "$pids"
      comm=$("$DXB_PS" -o comm= -p "$pids" 2> /dev/null) || comm=''
      dxb_warn "the sound card keeps the name $want until it is replugged or the Pi restarts (in use by ${comm:-process $pids})"
      return 0
    fi
  fi
  if "$DXB_SYS_WRITE" "$card/id" "$id" 2> /dev/null && { read -r cid < "$card/id"; [[ $cid == "$id" ]]; }; then
    dxb_info "radio $name: sound card id restored to $id"
    return 0
  fi
  # the id will not take: re-enumerate the USB device, which brings the card back under its own id
  real=$("$DXB_READLINK" -f "$card"); ctx=$(_dxb_radio_usb_ctx "$real")
  if [[ -z $ctx ]]; then
    dxb_warn "the sound card keeps the name $want until it is replugged or the Pi restarts"
    return 0
  fi
  read -r _ _ real <<< "$ctx"
  dev=${real##*/}
  if ! "$DXB_SYS_WRITE" "$drv/unbind" "$dev" 2> /dev/null; then
    dxb_warn "the sound card keeps the name $want until it is replugged or the Pi restarts"
    return 0
  fi
  "$DXB_SLEEP" 3
  if ! "$DXB_SYS_WRITE" "$drv/bind" "$dev" 2> /dev/null; then
    dxb_warn "radio $name: could not bind USB device $dev again; replug it"
    return 0
  fi
  # the card comes back a moment after the bind; say success only once it carries the recorded id
  for i in 1 2 3 4 5; do
    "$DXB_SLEEP" 1
    found=0
    for c in "$snd"/card*; do
      [[ -f $c/id ]] || continue
      read -r cid < "$c/id"
      [[ $cid == "$id" ]] && found=1
    done
    (( found )) && break
  done
  if (( found )); then
    dxb_info "radio $name: USB device $dev re-enumerated to restore the sound card id $id"
  else
    dxb_warn "the sound card did not come back as $id after re-enumeration; replug it or restart the Pi"
  fi
  return 0
}

_dxb_radio_set_owner() { dxb_radio_save "$(jq -c --arg n "$1" --arg a "$2" '.radios[$n] |= (.owner = $a | .assignment_epoch = ((.assignment_epoch // 0) + 1))' <<< "$DXB_RADIOS")"; }

# ---- presence and runtime state ------------------------------------------------------------
# A path identifies a USB function's location, not a replacement plugged into it.
# Match any recorded identity fields, including a known empty serial. Legacy
# path-only pins retain their existing behavior; duplicate observations are unknown.
_dxb_radio_kernel_for() {
  jq -r --arg p "$1" --arg k "$2" --argjson pin "${3:-null}" '
    [.[].functions[] | select(.path == $p and .kind == $k)]
    | if length == 1 then .[0]
        | select($pin == null or
            ((($pin | has("vidpid") | not) or
                (($pin.vidpid | type) == "string" and
                 ($pin.vidpid | test("^[0-9a-fA-F]{4}:[0-9a-fA-F]{4}$")) and .vidpid == $pin.vidpid)) and
             (($pin | has("serial") | not) or
                (($pin.serial | type) == "string" and .serial == $pin.serial))))
        | select((.kernel | type) == "string" and (.kernel | length) > 0) | .kernel
      else empty end' <<< "$DXB_RADIO_SCAN"
}

# dxb_radio_kernel_names NAME: {"audio":"card1","cat":"ttyUSB0","hid":null,"ptt_serial":null} for this boot.
dxb_radio_kernel_names() {
  local r k kind path out='{}'
  r=$(dxb_radio_get "$1") || return 3
  for k in audio cat hid ptt_serial; do
    case $k in audio) kind=audio ;; hid) kind=hid ;; *) kind=serial ;; esac
    path=$(jq -r --arg k "$k" '.[$k].path // empty' <<< "$r")
    if [[ -n $path ]]; then
      out=$(jq -c --arg k "$k" --arg v "$(_dxb_radio_kernel_for "$path" "$kind" "$(jq -c --arg k "$k" '.[$k]' <<< "$r")")" '.[$k] = (if $v == "" then null else $v end)' <<< "$out")
    else
      out=$(jq -c --arg k "$k" '.[$k] = null' <<< "$out")
    fi
  done
  printf '%s\n' "$out"
}

# dxb_radio_alsa_id KERNEL: the ALSA id card KERNEL carries right now (empty when unknown).
# udev's ATTR{id}= only applies at card registration, so an already-registered card keeps the
# id it was born with until it is replugged or the Pi reboots.
dxb_radio_alsa_id() {
  local v=''
  [[ -n $1 && -f $DXB_SYSFS_ROOT/class/sound/$1/id ]] && read -r v < "$DXB_SYSFS_ROOT/class/sound/$1/id"
  printf '%s' "$v"
}

# _dxb_radio_report_alsa_id NAME: say so once per apply while the card still answers to its old id.
_dxb_radio_report_alsa_id() {
  local kernel id
  kernel=$(jq -r '.audio // empty' <<< "$(dxb_radio_kernel_names "$1")")
  [[ -n $kernel ]] || return 0
  id=$(dxb_radio_alsa_id "$kernel")
  [[ -z $id || $id == "${1^^}" ]] || dxb_info "radio $1: audio id takes effect on replug or reboot"
}

# Legacy service programs set TX drive in software and need unity PCM playback.
# Session programs own their mixer settings. A hardware monitor can key an
# audio-triggered PTT circuit if it routes received audio back to an output.
dxb_radio_alsa_levels() {
  local name=$1 kernel num ctl caps
  [[ $(jq -r --arg n "$name" '.radios[$n].wiring' <<< "$DXB_RADIOS") != names ]] || return 0
  kernel=$(jq -r '.audio // empty' <<< "$(dxb_radio_kernel_names "$name")")
  [[ -n $kernel ]] || return 0
  num=${kernel#card}
  command -v "$DXB_AMIXER" > /dev/null 2>&1 || { dxb_warn "radio $name: amixer is not installed; playback levels left as they are"; return 0; }
  # "NAME,INDEX" is how amixer names a control with a non-zero index ('PCM',1 -> PCM,1)
  while IFS= read -r ctl; do
    [[ ${ctl%,*} == PCM ]] || continue
    caps=$("$DXB_AMIXER" -c "$num" sget "$ctl" 2> /dev/null | sed -n 's/^ *Capabilities: //p')
    if [[ " $caps " == *" pvolume "* ]]; then
      "$DXB_AMIXER" -q -c "$num" sset "$ctl" playback 0dB unmute > /dev/null 2>&1 \
        || "$DXB_AMIXER" -q -c "$num" sset "$ctl" playback 100% unmute > /dev/null 2>&1 \
        || dxb_warn "radio $name: could not set $ctl on sound card $num"
    elif [[ " $caps " == *" pswitch "* ]]; then
      "$DXB_AMIXER" -q -c "$num" sset "$ctl" playback unmute > /dev/null 2>&1 || dxb_warn "radio $name: could not unmute $ctl on sound card $num"
    fi
  done <<< "$("$DXB_AMIXER" -c "$num" scontrols 2> /dev/null | sed -n "s/^Simple mixer control '\(.*\)',\([0-9]*\)$/\1,\2/p")"
  "$DXB_ALSACTL" store "$num" > /dev/null 2>&1 || dxb_warn "radio $name: could not save the mixer levels (alsactl store $num)"
}

# dxb_radio_present NAME: 0 when every pinned function was found in the current scan, else 4.
dxb_radio_present() {
  local r names
  r=$(dxb_radio_get "$1") || return 3
  names=$(dxb_radio_kernel_names "$1")
  jq -e --argjson n "$names" '[["audio","cat","hid","ptt_serial"][] as $k | select(.[$k] != null) | $n[$k]] | all(. != null)' <<< "$r" > /dev/null || return 4
}

dxb_radio_wire_hash() { jq -c '{audio, cat, hid, ptt_serial, ptt, rig, rigctld_port, wiring} + (if .aprs_capture == "buffered" then {aprs_capture} else {} end)' <<< "$1" | sha256sum | cut -c1-16; }

# dxb_radio_write_state: the runtime mirror the console and status read.
dxb_radio_write_state() {
  local n out='{}' present names content
  for n in $(dxb_radio_names); do
    if dxb_radio_present "$n"; then present=true; else present=false; fi
    names=$(dxb_radio_kernel_names "$n")
    out=$(jq -c --arg n "$n" --argjson p "$present" --argjson k "$names" --arg s "$(dxb_rigctld_state "$n")" \
      --arg a "$(dxb_radio_alsa_id "$(jq -r '.audio // empty' <<< "$names")")" \
      --arg h "$(dxb_radio_wire_hash "$(dxb_radio_get "$n")")" --arg w "$(_dxb_radio_wired_get "$n")" \
      '.[$n] = {present: $p, kernel: $k, rigctld: $s, alsa_id: (if $a == "" then null else $a end), wire_hash: $h, wired_hash: $w}' <<< "$out")
  done
  mkdir -p "$(dirname "$DXB_RADIOS_STATE")" 2> /dev/null
  content=$(jq -c --argjson r "$out" '{generated: (now | todate), radios: $r}' <<< '{}')
  dxb_write_if_changed "$DXB_RADIOS_STATE" "$content" 644
  [[ -f $DXB_RADIOS_STATE && $(< "$DXB_RADIOS_STATE") == "$content" ]] || { dxb_error "could not write $DXB_RADIOS_STATE"; return 6; }
  return 0
}
# _dxb_radio_wired_get NAME: the hash NAME's owner was last wired with, or empty.
_dxb_radio_wired_get() { jq -r --arg n "$1" '.[$n] // ""' "$DXB_WIRED_FILE" 2> /dev/null; }

# _dxb_radio_wired_load: the marks file as a JSON object; {} when missing, unparsable or not an
# object (a corrupt file is replaced, never merged into).
_dxb_radio_wired_load() {
  local cur
  if cur=$(jq -c . "$DXB_WIRED_FILE" 2> /dev/null) && jq -e 'type == "object"' <<< "$cur" > /dev/null 2>&1; then printf '%s\n' "$cur"; else echo '{}'; fi
}

# _dxb_radio_wired_write JSON: the marks file, pruned to radios that still exist. 0 ok, 6 error.
# Refuses anything but a JSON object: an empty or failed jq result must never truncate the file.
_dxb_radio_wired_write() {
  local j
  jq -e 'type == "object"' <<< "$1" > /dev/null 2>&1 || { dxb_error "refusing to write $DXB_WIRED_FILE: not an object"; return 6; }
  j=$(jq -c --argjson names "$(jq -c '.radios | keys' <<< "$DXB_RADIOS")" 'with_entries(select(.key as $k | $names | index($k)))' <<< "$1") || return 6
  mkdir -p "$(dirname "$DXB_WIRED_FILE")" 2> /dev/null
  dxb_write_if_changed "$DXB_WIRED_FILE" "$j" 600
  [[ -f $DXB_WIRED_FILE && $(< "$DXB_WIRED_FILE") == "$j" ]] || { dxb_error "could not write $DXB_WIRED_FILE"; return 6; }
}

# _dxb_radio_mark_wired NAME HASH: remember that the owner was wired with these inputs, then
# refresh the mirror so status shows it. 0 ok (a mirror that could not be refreshed is only a
# warning: the next apply rewrites it), 6 when the mark itself could not be written.
_dxb_radio_mark_wired() {
  _dxb_radio_wired_write "$(jq -c --arg n "$1" --arg h "$2" '.[$n] = $h' <<< "$(_dxb_radio_wired_load)")" || return 6
  dxb_radio_write_state || dxb_warn "radio $1: wiring recorded, but the status mirror could not be refreshed"
  return 0
}

# _dxb_radio_unmark_wired NAME: forget the mark (the radio is gone). 0 ok, 6 error.
_dxb_radio_unmark_wired() {
  [[ -f $DXB_WIRED_FILE ]] || return 0
  _dxb_radio_wired_write "$(jq -c --arg n "$1" 'del(.[$n])' <<< "$(_dxb_radio_wired_load)")"
}

# dxb_radio_apply [hotplug]: derive everything from the record. 0 ok, 6 derived-state error, 7 re-wire error
# (or an enabled session that could not be started again).
# udev can start a hotplug apply at any moment, so the whole run is serialized on
# $DXB_RUN_DIR/apply.lock (fd 9); a second apply waits up to DXB_RADIO_APPLY_LOCK_WAIT
# seconds instead of interleaving its writes. A failed lock returns 6 without applying.
# Missing lock support or an inaccessible lock is also an error: concurrent runs
# can read different desired records and interleave device and service changes.
# shellcheck disable=SC2120,SC2119  # called with no argument (default "full") from provision_radio and the CLI's "apply"; only "hotplug" passes one
dxb_radio_apply() {
  _dxb_radio_with_apply_lock _dxb_radio_apply "${1:-full}"
}

# Fixed trusted synchronous callbacks only. Publication and derived apply use
# the same gate; callers must not extend it across service-dependent waits.
_dxb_radio_with_apply_lock() {
  local rc
  if ! mkdir -p "$DXB_RUN_DIR" 2> /dev/null; then
    dxb_error "could not create the apply lock directory $DXB_RUN_DIR"
    return 6
  fi
  if ! exec 9> "$DXB_RUN_DIR/apply.lock"; then
    dxb_error "could not open the apply lock $DXB_RUN_DIR/apply.lock"
    return 6
  fi
  if command -v "$DXB_FLOCK" > /dev/null 2>&1; then
    if ! "$DXB_FLOCK" -w "$DXB_RADIO_APPLY_LOCK_WAIT" 9; then
      dxb_error "could not lock $DXB_RUN_DIR/apply.lock within $DXB_RADIO_APPLY_LOCK_WAIT seconds; another radio apply may still be running; try again"
      exec 9>&-
      return 6
    fi
  else
    dxb_error "flock is not installed; cannot lock the radio apply"
    exec 9>&-
    return 6
  fi
  "$@"; rc=$?
  exec 9>&-
  return $rc
}

_dxb_radio_apply() {
  local mode=${1:-full} n r present rc=0 wrc h wired owner
  local -A kinds=()
  dxb_radio_load || return 6
  # Apply/hotplug can change routing without a record save. Invalidate old
  # evidence under the apply lock before any scanner or derived-state work.
  dxb_program_generation_advance || return 6
  dxb_radio_scan_cache
  if [[ $mode != hotplug ]]; then
    dxb_radio_udev_write "$DXB_RADIOS"; wrc=$?; (( wrc == 6 )) && rc=6
    dxb_radio_aprs_pcm_config || rc=6
    dxb_radio_modprobe_install > /dev/null; (( $? == 6 )) && rc=6
  fi
  for n in $(dxb_radio_names); do
    r=$(dxb_radio_get "$n")
    if dxb_radio_present "$n"; then present=1; else present=0; dxb_info "radio $n: device absent"; fi
    (( present )) && _dxb_radio_report_alsa_id "$n"
    kinds[$n]=$(dxb_radio_owner_kind "$n")
    # a radio leaving flrig control: flrig lets go of the CAT port before rigctld takes it back
    [[ $(jq -r '.rig.control // "hamlib"' <<< "$r") == flrig ]] || _dxb_radio_apply_flrig "$n" "$r" "$present"
    dxb_rigctld_sync "$n" "$r" "$present" "${kinds[$n]}" || rc=6
    dxb_audio_sync "$n" "$present" "${kinds[$n]}"
  done
  # shellcheck disable=SC2046
  dxb_rigctld_stop_all_except $(dxb_radio_names)
  # shellcheck disable=SC2046
  dxb_audio_stop_all_except $(dxb_radio_names)
  dxb_radio_write_state || rc=6
  for n in $(dxb_radio_names); do
    r=$(dxb_radio_get "$n")
    [[ $(jq -r '.rig.control // "hamlib"' <<< "$r") == flrig ]] || continue
    if dxb_radio_present "$n"; then present=1; else present=0; fi
    _dxb_radio_apply_flrig "$n" "$r" "$present" || { (( rc == 0 )) && rc=7; }
  done
  for n in $(dxb_radio_names); do
    r=$(dxb_radio_get "$n"); owner=$(jq -r '.owner' <<< "$r")
    [[ -n $owner ]] || continue
    # a session program wires itself when its session starts (ruling 7): apply only follows presence
    if [[ ${kinds[$n]:-} == session ]]; then
      _dxb_radio_apply_session "$n" "$owner" || { (( rc == 0 )) && rc=7; }
      continue
    fi
    dxb_radio_present "$n" || continue
    dxb_radio_alsa_levels "$n"
    h=$(dxb_radio_wire_hash "$r"); wired=$(_dxb_radio_wired_get "$n")
    [[ $h == "$wired" ]] && continue
    # apply never starts these owners' units, and wiring needs the owner's API. At boot the hotplug apply runs
    # before graywolf.service, so a due re-wire is left for dxberry-radio-wire.service (the same
    # apply, ordered after graywolf) or the next udev event; a hand-run apply says so louder.
    if dxb_app_load "$owner" 2> /dev/null; then
      if systemctl is-failed --quiet "$(dxb_app_unit "$owner")"; then
        dxb_error "radio $n: owner $owner's unit has failed; not re-wired"; (( rc == 0 )) && rc=7
        continue
      fi
      if ! systemctl is-active --quiet "$(dxb_app_unit "$owner")"; then
        if [[ $mode == hotplug ]]; then dxb_info "radio $n: $owner is not running; it will be wired once it is up"
        else dxb_warn "radio $n: $owner is not running, so its wiring was not updated; start it (dxberry-radio claim $n $owner) or it will be wired at the next boot"; fi
        continue
      fi
      # the owner may still be starting (this apply runs right after graywolf.service at boot)
      if declare -F "app_${owner}_wait_ready" > /dev/null && ! "app_${owner}_wait_ready"; then
        dxb_error "radio $n: $owner did not become ready; not re-wired"; (( rc == 0 )) && rc=7
        continue
      fi
    fi
    # the guard is always true in production (radio.sh defines dxb_app_rewire below); it is kept
    # so a test can source this module alone, or stub the re-wire, without apply falling over
    if declare -F dxb_app_rewire > /dev/null; then
      if dxb_app_rewire "$n"; then
        _dxb_radio_mark_wired "$n" "$h" || dxb_warn "radio $n: could not record the wiring hash; it will be re-wired on the next apply"
      else
        dxb_error "radio $n: re-wiring owner $owner failed"; (( rc == 0 )) && rc=7
      fi
    fi
  done
  return $rc
}

# ---- the radios' sound servers (design 8.1) ---------------------------------------------------
# dxb_audio_sync NAME PRESENT(0|1) [OWNER_KIND]: the radio's sound server, dxberry-audio@NAME
# (provision/bin/dxberry-audio), runs while the radio is plugged in, has an audio device and no
# owner: started when it is not running, its earlier failures and start limit cleared first. It is
# stopped while the radio is absent or has no audio device, whoever owns the radio (a replug
# comes back to a fresh server: one left running loses its card for good), and while Graywolf (any
# owner that is not a session program) has its card. For a present radio a session program owns,
# the start and stop are that session's (dxberry-app prepare and stopped). Nothing is asked before
# the unit is installed: an update's apply runs before its setup installs it (provision_station
# syncs the servers then). A start or stop that fails is a warning. Always 0.
dxb_audio_sync() {
  local n=$1 present=$2 kind=${3:-} sc=${DXB_SYSTEMCTL:-systemctl} u="dxberry-audio@$1.service" audio why
  _dxb_audio_unit_installed || return 0
  [[ -n $kind ]] || kind=$(dxb_radio_owner_kind "$n")
  audio=$(jq -r --arg n "$n" '.radios[$n].audio != null' <<< "$DXB_RADIOS")
  if [[ $kind == session ]] && (( present )) && [[ $audio == true ]]; then return 0; fi
  if (( present )) && [[ $kind == none && $audio == true ]]; then
    "$sc" is-active --quiet "$u" 2> /dev/null < /dev/null && return 0
    "$sc" reset-failed "$u" > /dev/null 2>&1 < /dev/null
    if "$sc" --no-block start "$u" > /dev/null 2>&1 < /dev/null; then dxb_info "radio $n: sound server start queued (journalctl -u $u)"
    else dxb_warn "radio $n: could not start $u; the browser has no audio for it"; fi
    return 0
  fi
  _dxb_audio_running "$u" || return 0
  if [[ $audio != true ]]; then why="no audio device"
  elif (( ! present )); then why="radio absent"
  else why="$(jq -r --arg n "$n" '.radios[$n].owner' <<< "$DXB_RADIOS") has the sound card"; fi
  if "$sc" stop "$u" > /dev/null 2>&1 < /dev/null; then dxb_info "radio $n: sound server stopped ($why)"
  else dxb_warn "radio $n: could not stop $u ($why)"; fi
  return 0
}

# dxb_audio_stop_all_except NAME...: stop the sound servers of radios that left the record.
dxb_audio_stop_all_except() {
  local u n sc=${DXB_SYSTEMCTL:-systemctl} keep=" $* "
  _dxb_audio_unit_installed || return 0
  while IFS= read -r u; do
    [[ $u =~ ^dxberry-audio@([a-z][a-z0-9-]*)\.service$ ]] || continue
    n=${BASH_REMATCH[1]}
    [[ $keep == *" $n "* ]] && continue
    if "$sc" stop "$u" > /dev/null 2>&1 < /dev/null; then dxb_info "radio $n: sound server stopped (radio no longer in the record)"
    else dxb_warn "radio $n: could not stop $u (radio no longer in the record)"; fi
  done < <("$sc" list-units --all --plain --no-legend 'dxberry-audio@*' 2> /dev/null < /dev/null | awk '$3 != "inactive" && $3 != "failed" { print $1 }')
  return 0
}

# dxb_audio_sync_all: dxb_audio_sync for every radio in the record, and the servers of radios that
# left it stopped (provision_station, once it has installed the unit). Always 0.
dxb_audio_sync_all() {
  local n present
  dxb_radio_load || return 0
  dxb_radio_scan_cache
  for n in $(dxb_radio_names); do
    present=0; dxb_radio_present "$n" && present=1
    dxb_audio_sync "$n" "$present"
  done
  # shellcheck disable=SC2046
  dxb_audio_stop_all_except $(dxb_radio_names)
  return 0
}

_dxb_audio_unit_installed() { [[ -f ${DXB_SYSTEMD_DIR:-/etc/systemd/system}/dxberry-audio@.service ]]; }
# _dxb_audio_running UNIT: 0 when UNIT runs, or is starting or restarting
_dxb_audio_running() {
  case $("${DXB_SYSTEMCTL:-systemctl}" is-active "$1" 2> /dev/null < /dev/null) in
    active|activating|reloading|deactivating) return 0 ;;
  esac
  return 1
}

# _dxb_radio_apply_flrig NAME RADIO_JSON PRESENT(0|1): flrig is a radio's rig control, not its owner
# (spec: kind rigcontrol), so apply itself runs its session, dxberry-screen@flrig-NAME. A present
# radio whose rig.control is flrig gets the session enabled and started; an absent one gets it
# stopped (it stays enabled and comes back with the radio, no waiting marker). Any other radio
# gets a session left from flrig stopped and disabled (found by its wants link or env file, with no systemctl call otherwise). flrig must be installed; if
# not, one warning and nothing else. 0 ok, 1 start failed.
_dxb_radio_apply_flrig() {
  local n=$1 control u
  control=$(jq -r '.rig.control // "hamlib"' <<< "$2")
  u=$(dxb_app_session_unit flrig "$n")
  if [[ $control != flrig ]]; then
    # only a radio that had flrig has anything to undo: an enabled unit (its wants link) or a
    # session env file left in /run; no systemctl call at all for a radio that never did
    local envf wants
    envf=$(_dxb_sessions_dir)/flrig-$n.env; wants=${DXB_SYSTEMD_DIR:-/etc/systemd/system}/multi-user.target.wants/$u
    if [[ -e $envf || -e $wants || -L $wants ]]; then
      systemctl stop "$u" > /dev/null 2>&1 || dxb_warn "radio $n: could not stop $u"
      systemctl disable "$u" > /dev/null 2>&1 || dxb_warn "radio $n: could not disable $u"
      rm -f "$envf"
      dxb_info "radio $n: $u stopped and disabled (rig control is not flrig)"
    fi
    return 0
  fi
  if (( ! $3 )); then
    # unconditionally: a session still starting is not "active" yet
    systemctl stop "$u" > /dev/null 2>&1 || dxb_warn "radio $n: could not stop $u"
    return 0
  fi
  if ! (dxb_app_load flrig && dxb_app_is_installed flrig) > /dev/null 2>&1; then
    dxb_warn "radio $n: rig control is flrig but flrig is not installed; install it from Programs"
    return 0
  fi
  systemctl is-enabled --quiet "$u" > /dev/null 2>&1 \
    || systemctl enable "$u" > /dev/null 2>&1 || { dxb_error "radio $n: could not enable $u"; return 1; }
  systemctl is-active --quiet "$u" && return 0
  systemctl --no-block start "$u" || { dxb_error "radio $n: could not start $u"; return 1; }
  dxb_info "radio $n: starting flrig"
}

# _dxb_radio_apply_session NAME APP: an unplugged radio's session is stopped (never disabled); one
# that was running and is enabled is marked as waiting for its radio. When the radio is back, an
# enabled session that is not running is started without waiting (this can run inside
# dxberry-radio-hotplug.service) - but only when the marker says the radio's absence stopped it.
# A program the operator quit from its own menu, before or after an unplug, stays stopped until
# the next boot or Start (ruling 9). 0 ok, 1 start failed.
_dxb_radio_apply_session() {
  local n=$1 app=$2 u marker waiting=0 was_active=0
  u=$(dxb_app_session_unit "$app" "$n"); marker=$(_dxb_session_marker "$app" "$n")
  if ! dxb_radio_present "$n"; then
    systemctl is-active --quiet "$u" && was_active=1
    systemctl stop "$u" > /dev/null 2>&1 || dxb_warn "radio $n: could not stop $u"
    if (( was_active )) && [[ $(systemctl is-enabled "$u" 2> /dev/null) == enabled ]]; then
      { _dxb_sessions_ensure && : > "$marker"; } 2> /dev/null \
        || dxb_warn "radio $n: could not write $marker; start $app again by hand when the radio is back"
    fi
    return 0
  fi
  [[ -e $marker ]] && waiting=1
  rm -f "$marker"
  (( waiting )) || return 0
  [[ $(systemctl is-enabled "$u" 2> /dev/null) == enabled ]] || return 0
  systemctl is-active --quiet "$u" && return 0
  systemctl --no-block start "$u" || { dxb_error "radio $n: could not start $u"; return 1; }
  dxb_info "radio $n: starting $app again"
}

# ---- applications --------------------------------------------------------------------------
# Unattended PTT must have an explicit release path through the radio's rigctld.
dxb_gateway_ptt() {
  jq -r '(.ptt.method == "rigctld" and .rig.ptt_type != "NONE") or (.ptt.method=="cm108" and .hid!=null) or (.ptt.method=="gpio" and .ptt.gpio_line!=null)' <<< "$1"
}
dxb_app_list() { local f; for f in "$DXB_APPS_DIR"/*.sh; do [[ -f $f ]] || continue; f=${f##*/}; echo "${f%.sh}"; done; }
dxb_app_load() {
  [[ $1 =~ ^[a-z][a-z0-9_]{0,15}$ && -f $DXB_APPS_DIR/$1.sh ]] || { dxb_error "no such application: $1 (available: $(dxb_app_list | tr '\n' ' '))"; return 3; }
  # shellcheck disable=SC1090
  source "$DXB_APPS_DIR/$1.sh"
}

# The module contract's optional functions and their defaults (spec 6.2): app_<a>_kind prints
# radio | rigcontrol | service (absent: radio); app_<a>_session prints yes when the program runs
# one session unit per radio (absent: no); app_<a>_installed returns 0 when the program is
# installed (absent: installed); app_<a>_multi prints no when it runs on one radio at a time
# (absent: yes); app_<a>_companions RADIO prints the units that run beside the program's session,
# one per line (absent: none): the session's prepare step starts them once its env file exists (a
# failure is a warning), its stopped step stops them; app_<a>_wire_each_start prints yes when a
# session program's wiring must run at every start of its session, not only when the radio's wiring
# hash changed (absent: no; flrig, whose transceiver the operator can switch inside the program).
# Every one of these needs the module loaded first (dxb_app_load).
dxb_app_kind() { if declare -F "app_$1_kind" > /dev/null; then "app_$1_kind"; else echo radio; fi; }
dxb_app_is_session() { declare -F "app_$1_session" > /dev/null && [[ $("app_$1_session") == yes ]]; }
dxb_app_is_installed() { declare -F "app_$1_installed" > /dev/null || return 0; "app_$1_installed"; }
dxb_app_is_multi() { declare -F "app_$1_multi" > /dev/null || return 0; [[ $("app_$1_multi") != no ]]; }

# dxb_app_load_owner APP: dxb_app_load for a program that is about to own a radio. 0 ok, 3 when
# the module is missing, is not a radio program, or the program is not installed.
dxb_app_load_owner() {
  dxb_app_load "$1" || return 3
  [[ $(dxb_app_kind "$1") == radio ]] || { dxb_error "$1 cannot own a radio"; return 3; }
  if ! dxb_app_is_installed "$1"; then
    # Graywolf is part of DXBerry, not one of the Programs: provisioning installs it
    if [[ $1 == graywolf ]]; then dxb_error "Graywolf is not installed; it is part of DXBerry: run sudo dxberry-provision to put it back"
    else dxb_error "$1 is not installed; install it from Programs"; fi
    return 3
  fi
}

# dxb_app_catalog: [{name, label, kind, session, installed}] for every radio-kind module, the label
# from the module's optional app_<app>_label (else the name). Each module is read in a subshell,
# so loading one defines nothing here; one that cannot be loaded is left out.
dxb_app_catalog() {
  local a row out='[]'
  for a in $(dxb_app_list); do
    row=$(
      dxb_app_load "$a" 2> /dev/null || exit 1
      [[ $(dxb_app_kind "$a") == radio ]] || exit 1
      label=''; declare -F "app_${a}_label" > /dev/null && label=$("app_${a}_label")
      session=false; dxb_app_is_session "$a" && session=true
      installed=false; dxb_app_is_installed "$a" && installed=true
      jq -cn --arg n "$a" --arg l "${label:-$a}" --argjson s "$session" --argjson i "$installed" \
        '{name: $n, label: $l, kind: "radio", session: $s, installed: $i}'
    ) || continue
    out=$(jq -c --argjson r "$row" '. + [$r]' <<< "$out")
  done
  printf '%s\n' "$out"
}
dxb_app_owned() { jq -r --arg a "$1" '[.radios[] | select(.owner == $a)] | length' <<< "$DXB_RADIOS"; }
# dxb_app_unit APP [RADIO]: the unit that runs APP (for RADIO, when the program runs one per radio).
dxb_app_unit() { "app_$1_unit" "${@:2}"; }
dxb_app_wire() {
  dxb_radio_alsa_levels "$2"
  [[ $(jq -r --arg n "$2" '.radios[$n].wiring' <<< "$DXB_RADIOS") == names ]] && return 0
  "app_$1_wire" "$2" || return 7
  if [[ $("app_$1_needs_service_restart") == yes ]]; then systemctl restart "$(dxb_app_unit "$1")" || return 7; fi
  return 0
}
dxb_app_unwire() { [[ $(jq -r --arg n "$2" '.radios[$n].wiring' <<< "$DXB_RADIOS") == names ]] && return 0; "app_$1_unwire" "$2"; }
dxb_app_start() {
  local u; u=$(dxb_app_unit "$1")
  systemctl is-active --quiet "$u" || systemctl start "$u" || { dxb_error "could not start $u"; return 5; }
  if declare -F "app_$1_wait_ready" > /dev/null; then "app_$1_wait_ready" || { dxb_error "$u did not become ready"; return 5; }; fi
  return 0
}

# ---- program sessions (spec 7.2): one unit per program per radio ----------------------------
# A session is enabled when it is claimed and disabled when it is stopped, switched or released,
# so a reboot starts exactly the sessions that were running.
dxb_app_session_unit() { printf 'dxberry-screen@%s-%s.service\n' "$1" "$2"; }
# the screen sockets only (sticky, written by the sessions themselves; root never writes there)
_dxb_screens_dir() { printf '%s\n' "${DXB_SCREENS_DIR:-$DXB_RUN_DIR/screens}"; }
# root's own session files: env files, waiting markers, the sessions' private directories
_dxb_sessions_dir() { printf '%s\n' "${DXB_SESSIONS_DIR:-$DXB_RUN_DIR/sessions}"; }
# _dxb_sessions_ensure: the sessions directory as tmpfiles makes it (0750 root:dxbscreen), when it
# is missing. 0 ok, 1 it could not be created.
_dxb_sessions_ensure() {
  local d; d=$(_dxb_sessions_dir)
  [[ -d $d ]] && return 0
  mkdir -p "$d" && chmod 0750 "$d" || return 1
  "${DXB_CHOWN:-chown}" "root:${DXB_APPS_SCREEN_GROUP:-dxbscreen}" "$d" 2> /dev/null || true
}
# _dxb_session_marker APP RADIO: the file that says "waiting for its radio to come back".
_dxb_session_marker() { printf '%s/%s-%s.waiting\n' "$(_dxb_sessions_dir)" "$1" "$2"; }

# dxb_app_session_start APP RADIO: enable and start the session, then wait up to
# DXB_SESSION_WAIT_S seconds (30) for it to be active. The unit's earlier failures are cleared
# first: three quick ones would otherwise refuse every start for a minute (its start limit).
# 0 ok, 5 failed.
dxb_app_session_start() {
  local u i wait=${DXB_SESSION_WAIT_S:-30}
  u=$(dxb_app_session_unit "$1" "$2")
  dxb_program_generation_advance || return 6
  rm -f "$(_dxb_session_marker "$1" "$2")"   # started by hand now: no longer waiting for the radio
  systemctl enable "$u" > /dev/null 2>&1 || { dxb_error "could not enable $u"; return 5; }
  systemctl reset-failed "$u" > /dev/null 2>&1
  systemctl --no-block start "$u" || { dxb_error "could not start $u"; return 5; }
  for (( i = 0; ; i++ )); do
    systemctl is-active --quiet "$u" && return 0
    (( i >= wait )) && break
    command sleep 1
  done
  dxb_error "$u did not become active within ${wait}s"
  return 5
}

# dxb_app_session_stop APP RADIO: stop and disable the session. Always 0 (a failure is a warning).
dxb_app_session_stop() {
  local u; u=$(dxb_app_session_unit "$1" "$2")
  rm -f "$(_dxb_session_marker "$1" "$2")"
  systemctl disable --now "$u" > /dev/null 2>&1 || dxb_warn "could not stop and disable $u"
  return 0
}

# dxb_app_stop_if_idle APP [RADIO]: a session program stops (and disables) RADIO's session only;
# any other program stops its one unit once it owns no radio.
dxb_app_stop_if_idle() {
  if dxb_app_is_session "$1"; then
    [[ -n ${2:-} ]] && dxb_app_session_stop "$1" "$2"
    return 0
  fi
  (( $(dxb_app_owned "$1") == 0 )) || return 0; systemctl stop "$(dxb_app_unit "$1")" && dxb_info "$1 stopped (owns no radio)"
}

# dxb_radio_owner_kind NAME: what owns NAME, as rigctld sees it - session (a session program),
# graywolf (any other owner, also one whose module cannot be loaded), or none.
dxb_radio_owner_kind() {
  local owner; owner=$(jq -r --arg n "$1" '.radios[$n].owner // ""' <<< "$DXB_RADIOS")
  [[ -n $owner ]] || { echo none; return 0; }
  if dxb_app_load "$owner" 2> /dev/null && dxb_app_is_session "$owner"; then echo session; else echo graywolf; fi
}

# dxb_app_rewire NAME: re-run the current owner's wiring (apply calls this when the inputs changed).
dxb_app_rewire() {
  local owner; owner=$(jq -r --arg n "$1" '.radios[$n].owner // ""' <<< "$DXB_RADIOS")
  [[ -n $owner ]] || return 0
  dxb_app_load "$owner" || return 3
  dxb_app_wire "$owner" "$1"
}

# _dxb_radio_let_go NAME OLD: the old owner lets go of NAME and the record shows it unowned. A
# session program's session is stopped and disabled (it wires itself when it starts, so there is
# nothing to unwire); any other owner is unwired and stopped if idle, as before. 0 ok, 6 record error.
_dxb_radio_let_go() {
  local name=$1 cur=$2
  if dxb_app_load "$cur" 2> /dev/null && dxb_app_is_session "$cur"; then
    dxb_app_stop_if_idle "$cur" "$name"
    _dxb_radio_set_owner "$name" "" || return 6
  else
    if dxb_app_load "$cur"; then dxb_app_unwire "$cur" "$name"; fi
    _dxb_radio_set_owner "$name" "" || return 6
    dxb_app_load "$cur" 2> /dev/null && dxb_app_stop_if_idle "$cur"
  fi
  return 0
}

# _dxb_radio_rigctld_for NAME KIND: rigctld follows the owner's kind (cm108/gpio PTT keyed by
# rigctld only for a session program). A failure is a warning: the next apply tries again.
_dxb_radio_rigctld_for() {
  local present=0
  dxb_radio_present "$1" && present=1
  dxb_rigctld_sync "$1" "$(dxb_radio_get "$1")" "$present" "$2" \
    || dxb_warn "radio $1: rigctld could not be updated for its new owner; the next apply tries again"
}

# _dxb_radio_settle NAME OLD: after a non-session OLD owner let go of NAME and is still running (it
# owns other radios), make sure it has really restarted without NAME's channel, so it no longer
# holds NAME's HID or GPIO line when rigctld opens them. Graywolf's unwire only queued a
# --no-block restart, which the old process can outlive; a blocking try-restart merges with that
# job (or restarts once more) and returns only when the old process is gone. Then the module's
# app_<old>_wait_ready, when it has one. A failure is a warning: an old owner that is not running
# holds nothing.
_dxb_radio_settle() {
  local name=$1 cur=$2 u
  dxb_app_load "$cur" 2> /dev/null || return 0
  dxb_app_is_session "$cur" && return 0
  u=$(dxb_app_unit "$cur")
  systemctl is-active --quiet "$u" || return 0
  systemctl try-restart "$u" || { dxb_warn "radio $name: could not restart $u after it let go"; return 0; }
  if declare -F "app_${cur}_wait_ready" > /dev/null; then
    "app_${cur}_wait_ready" || dxb_warn "radio $name: $cur did not become ready again after letting go"
  fi
  return 0
}

# _dxb_radio_claim_present NAME: waits can outlive an unplug or replacement.
# Refresh scanner metadata without extending apply exclusion over service waits.
# Existing caller record serialization remains unchanged.
# This is a presence checkpoint, not complete handover/source authority.
_dxb_radio_claim_present() {
  dxb_radio_scan_cache
  dxb_radio_present "$1" || { dxb_error "radio $1 is not plugged in"; return 4; }
}

# _dxb_radio_claim_session NAME APP CUR: claim for a session program (APP loaded). The old owner
# lets go first (Graywolf must have closed the HID before rigctld opens it for CM108 PTT), then
# rigctld follows, then the session starts; it wires itself in its own prepare step (ruling 7).
_dxb_radio_claim_session() {
  local name=$1 app=$2 cur=$3 other
  if ! dxb_app_is_multi "$app"; then
    other=$(jq -r --arg n "$name" --arg a "$app" '[.radios | to_entries[] | select(.key != $n and .value.owner == $a) | .key] | .[0] // empty' <<< "$DXB_RADIOS")
    [[ -z $other ]] || { dxb_error "$app runs on one radio at a time ($other)"; return 5; }
  fi
  if [[ $app == mercurygw ]]; then
    "${DXB_OPT:-/opt/dxberry}/bin/dxberry-gateway" check "$name" --json >/dev/null || return 5
  fi
  if [[ $app == varac || $app == xara ]]; then
    # The standalone monitor and VarAC's managed modem share the same local ports.
    # A manually configured VarAC can use a different local modem.
    other=$(jq -r --arg n "$name" --arg a "$app" '
      def needs_modem($owner):
        $owner == "xara" or ($owner == "varac" and .wiring == "full" and (.varac_modem == "auto" or .varac_modem == "receive"));
      .radios | select(.[$n] | needs_modem($a)) | to_entries[]
      | select(.key != $n and (.value | needs_modem(.owner))) | .key' <<< "$DXB_RADIOS")
    [[ -z $other ]] || { dxb_error "The local XARA modem is assigned to $other. Release that radio before switching $name."; return 5; }
  fi
  if [[ $cur == "$app" ]]; then
    dxb_app_session_start "$app" "$name" || return 5
    _dxb_radio_claim_present "$name" || return 4
    return 0
  fi
  if [[ -n $cur ]]; then
    _dxb_radio_let_go "$name" "$cur" || return 6
    dxb_info "radio $name released by $cur"
    _dxb_radio_settle "$name" "$cur"
    _dxb_radio_claim_present "$name" || return 4
  fi
  _dxb_radio_set_owner "$name" "$app" || return 6
  _dxb_radio_rigctld_for "$name" session
  if ! dxb_app_session_start "$app" "$name" || ! _dxb_radio_claim_present "$name"; then
    dxb_app_session_stop "$app" "$name"
    if ! _dxb_radio_set_owner "$name" ""; then
      dxb_error "radio $name: $app could not take it; release could not be confirmed; check radio status"
      return 8
    fi
    dxb_radio_scan_cache
    _dxb_radio_rigctld_for "$name" none
    dxb_error "radio $name: $app could not take it; left released"
    return 5
  fi
  dxb_info "radio $name now owned by $app"
}

# dxb_radio_claim NAME APP (spec section 9.2). 0 ok, 3 unknown, 4 absent (possibly after a wait),
# 5 failed (a new claim is released; a same-owner retry keeps its intent),
# 6 tracking/record error, 8 failed with an unconfirmed compensating release.
# rigctld belongs to the radio, not the hand-over (spec 9.2), so it is only touched when a session
# program gains or loses the radio: its env follows the owner's kind (rigctld keys cm108/gpio PTT
# for a session program). Between Graywolf-like owners nothing but the two apps' unit and
# app_<app>_* functions runs; the mirror is refreshed only as a side effect of the wiring mark.
dxb_radio_claim() {
  local name=$1 app=$2 cur from_session=0 present
  dxb_radio_get "$name" > /dev/null || return 3
  # Handovers can stop/unwire the old owner before saving the new one.
  dxb_program_generation_advance || return 6
  dxb_app_load_owner "$app" || return 3
  dxb_radio_present "$name" || { dxb_error "radio $name is not plugged in"; return 4; }
  cur=$(jq -r --arg n "$name" '.radios[$n].owner' <<< "$DXB_RADIOS")
  if dxb_app_is_session "$app"; then _dxb_radio_claim_session "$name" "$app" "$cur"; return $?; fi
  if [[ $cur == "$app" ]]; then
    # the unit may be stopped (a re-wire skipped at boot tells the operator to run this)
    dxb_app_start "$app" || return 5
    _dxb_radio_claim_present "$name" || return 4
    dxb_app_wire "$app" "$name" || return 5
    _dxb_radio_claim_present "$name" || return 4
    _dxb_radio_mark_wired "$name" "$(dxb_radio_wire_hash "$(dxb_radio_get "$name")")" \
      || dxb_warn "radio $name: could not record the wiring hash; it will be re-wired on the next apply"
    return 0
  fi
  if [[ -n $cur ]]; then
    [[ $(dxb_radio_owner_kind "$name") == session ]] && from_session=1
    _dxb_radio_let_go "$name" "$cur" || return 6
    dxb_info "radio $name released by $cur"
    _dxb_radio_claim_present "$name" || return 4
  fi
  _dxb_radio_set_owner "$name" "$app" || return 6
  # a session program had rigctld key cm108/gpio PTT: hand that back before Graywolf opens the HID
  (( from_session )) && _dxb_radio_rigctld_for "$name" graywolf
  # the radio's sound server lets go of the card before the program opens it (no apply runs here)
  dxb_audio_sync "$name" 1
  if ! dxb_app_start "$app" || ! _dxb_radio_claim_present "$name" \
    || ! dxb_app_wire "$app" "$name" || ! _dxb_radio_claim_present "$name"; then
    dxb_app_unwire "$app" "$name"
    if ! _dxb_radio_set_owner "$name" ""; then
      dxb_app_stop_if_idle "$app"
      dxb_error "radio $name: $app could not take it; release could not be confirmed; check radio status"
      return 8
    fi
    dxb_app_stop_if_idle "$app"
    # Startup itself may have failed after a device change, before the normal
    # checkpoint ran. Cleanup remains owed; audio uses a fresh presence answer.
    dxb_radio_scan_cache
    present=0; dxb_radio_present "$name" && present=1
    dxb_audio_sync "$name" "$present"
    dxb_error "radio $name: $app could not take it; left released"
    return 5
  fi
  _dxb_radio_mark_wired "$name" "$(dxb_radio_wire_hash "$(dxb_radio_get "$name")")" \
    || dxb_warn "radio $name: could not record the wiring hash; it will be re-wired on the next apply"
  dxb_info "radio $name now owned by $app"
}

# dxb_radio_release NAME (spec section 9.2, steps 3-4 with an empty owner). rigctld is untouched
# unless a session program let go (its cm108/gpio PTT goes back to the radio's default).
dxb_radio_release() {
  local name=$1 cur kind
  dxb_radio_get "$name" > /dev/null || return 3
  cur=$(jq -r --arg n "$name" '.radios[$n].owner' <<< "$DXB_RADIOS")
  [[ -n $cur ]] || return 0
  dxb_program_generation_advance || return 6
  kind=$(dxb_radio_owner_kind "$name")
  _dxb_radio_let_go "$name" "$cur" || return 6
  [[ $kind == session ]] && _dxb_radio_rigctld_for "$name" none
  # unowned now: the radio's sound server runs again (no apply runs here), once a program still
  # running for other radios (Graywolf) has let go of the card: its unwire only queued a restart
  [[ $kind == session ]] || _dxb_radio_settle "$name" "$cur"
  local present=0
  dxb_radio_scan_cache
  dxb_radio_present "$name" && present=1
  dxb_audio_sync "$name" "$present"
  dxb_info "radio $name released"
}

# ---- provisioning step ---------------------------------------------------------------------
DXB_RADIO_PACKAGES='libhamlib-utils gpsd gpsd-clients chrony alsa-utils psmisc'
# Set in run mode when dxb_gps_boot_config changed config.txt (spec section 10); on first boot
# the reboot at the end of the run happens regardless, so this is never set there.
# shellcheck disable=SC2034
DXB_RADIO_REBOOT_NEEDED=0

# provision_radio (spec section 10): packages, units, modprobe pinning, gpsd/chrony, time
# handoff from systemd-timesyncd to chrony, derived radio state, and the status lines. A failed
# apt install is a failed step named "radio", never fatal - the rest of the step still runs.
# --no-upgrade: installs what is missing, never upgrades (that is the Updates card's job).
provision_radio() {
  local n present=0 total=0 fix='{"fix":0,"receiver":false}'
  # shellcheck disable=SC2086
  if ! DEBIAN_FRONTEND=noninteractive apt-get install -y --no-upgrade $DXB_RADIO_PACKAGES > /dev/null 2>&1; then
    dxb_step_failed radio "could not install $DXB_RADIO_PACKAGES (no network?); rigctld and gpsd will be missing until a re-run"
  fi
  dxb_rigctld_install_units; (( $? == 6 )) && dxb_step_failed radio "could not install the rigctld or hotplug units"
  dxb_radio_modprobe_install > /dev/null; (( $? == 6 )) && dxb_step_failed radio "could not write $DXB_MODPROBE_FILE"
  systemctl disable --now systemd-timesyncd > /dev/null 2>&1 || true
  systemctl mask systemd-timesyncd > /dev/null 2>&1 || true
  systemctl enable chrony > /dev/null 2>&1 || dxb_step_failed radio "could not enable chrony"
  # DietPi drives systemd-timesyncd through CONFIG_NTP_MODE; hand the clock over only now that
  # chrony is in place. Writing it in dxberry-preboot would leave a Pi with no RTC on a stale
  # clock through DietPi's own first-run apt and the Graywolf TLS download.
  dxb_set_kv "$DXB_DIETPI_TXT" CONFIG_NTP_MODE 0 \
    || dxb_step_failed radio "could not set CONFIG_NTP_MODE=0 in $DXB_DIETPI_TXT"
  dxb_gps_configure
  if dxb_gps_boot_config; then
    if [[ ${DXB_MODE:-run} == run ]]; then
      # shellcheck disable=SC2034  # read by dxberry-provision after sourcing this file
      DXB_RADIO_REBOOT_NEEDED=1
      dxb_status_add "gps: reboot required (config.txt changed for GPS_DEVICE=${DXB_CFG[GPS_DEVICE]}${DXB_CFG[GPS_PPS]:+, PPS})"
    fi
  fi
  dxb_radio_apply
  case $? in
    6) dxb_step_failed radio "apply failed; see $DXB_LOG_FILE" ;;
    7) dxb_step_failed radio "an owner could not be re-wired; see $DXB_LOG_FILE" ;;
  esac
  for n in $(dxb_radio_names); do
    total=$(( total + 1 ))
    dxb_radio_present "$n" && present=$(( present + 1 ))
  done
  dxb_status_add "radio: $total radios, $present present (manage with: sudo dxberry-radio scan)"
  if (( DXB_CFG[_GPS] )); then
    fix=$(dxb_gps_fix)
    dxb_status_add "$(dxb_gps_status_line "$fix")"
  else
    dxb_status_add 'gps: off (GPS_DEVICE=none)'
  fi
  # the time line reads the fix mode, never the status text: a 2D/3D fix is what chrony can use
  dxb_status_add "time: chrony (gps $( [[ $(jq -r '.fix >= 2' <<< "$fix") == true ]] && echo present || echo absent ))"
  return 0
}
