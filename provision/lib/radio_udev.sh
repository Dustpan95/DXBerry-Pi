#!/bin/bash
# shellcheck shell=bash
# Derived udev rules and ALSA slot pinning for pinned radios (spec sections 7.1, 7.2).

: "${DXB_TEMPLATES:=/opt/dxberry/templates}"
: "${DXB_UDEV_RULES_FILE:=/etc/udev/rules.d/70-dxberry-radio.rules}"
: "${DXB_MODPROBE_FILE:=/etc/modprobe.d/dxberry-audio.conf}"
: "${DXB_UDEVADM:=udevadm}"

dxb_radio_udev_rules() {
  local head rules producer='/bin/systemctl --no-block start dxberry-radio-hotplug.service'
  # Experimental until manager delivery and update/rollback integration pass.
  [[ ${DXB_RADIO_EVENT_QUEUE:-off} != on ]] || producer='/opt/dxberry/bin/dxberry-radio-event enqueue'
  head=$(< "$DXB_TEMPLATES/70-dxberry-radio.rules.head") || return 6
  rules=$(jq -r '
    def pin:
      if (.path | test("^usb-[0-9]+:[0-9.]+:[0-9]+[.][0-9]+$") | not) then error("invalid USB path") else . end
      | "ENV{ID_PATH}==\"*-\(.path)\"" +
        (if has("vidpid") then
          if (.vidpid | test("^[0-9a-fA-F]{4}:[0-9a-fA-F]{4}$")) then
            (.vidpid | ascii_downcase | split(":")) as $id |
            ", ATTRS{idVendor}==\"\($id[0])\", ATTRS{idProduct}==\"\($id[1])\""
          else error("invalid USB vendor/product ID") end
        else "" end) +
        (if has("serial") then
          if (.serial | type) != "string" then error("invalid USB serial")
          elif (.serial | test("^[A-Za-z0-9_.:-]+$")) then ", ATTRS{serial}==\"\(.serial)\""
          else ", PROGRAM==\"/bin/bash /opt/dxberry/lib/radio-usb-serial.sh %p s\(.serial | @base64)\"" end
        else "" end);
    .radios | to_entries[] | .key as $n | .value as $r
    | "", "# \($n) - \($r.label // "" | gsub("[\r\n]"; " "))",
      (if $r.audio then "SUBSYSTEM==\"sound\", KERNEL==\"card*\", \($r.audio | pin), ATTR{id}=\"\($n | ascii_upcase)\", TAG+=\"dxberry-radio\"" else empty end),
      (if $r.cat then "SUBSYSTEM==\"tty\", \($r.cat | pin), SYMLINK+=\"dxberry/\($n)-cat\", TAG+=\"dxberry-radio\"" else empty end),
      (if $r.ptt_serial then "SUBSYSTEM==\"tty\", \($r.ptt_serial | pin), SYMLINK+=\"dxberry/\($n)-ptt\", TAG+=\"dxberry-radio\"" else empty end),
      (if $r.hid then "SUBSYSTEM==\"hidraw\", \($r.hid | pin), SYMLINK+=\"dxberry/\($n)-hid\", TAG+=\"dxberry-radio\"" else empty end)' <<< "$1") || return 6
  printf '%s\n' "$head"
  [[ -z $rules ]] || printf '%s\n' "$rules"
  # Second rule: on remove, udev replays the tags from its database, which cannot be verified
  # off-hardware. The fallback catches every remove in the three subsystems we care about
  # regardless. The opt-in producer retains a level-triggered request before
  # returning; direct starts of an active oneshot can lose the later scan.
  printf '\nTAG=="dxberry-radio", ACTION=="add|remove", RUN+="%s"\n' "$producer"
  printf 'ACTION=="remove", SUBSYSTEM=="sound|tty|hidraw", RUN+="%s"\n' "$producer"
}

# 0 written (udev reloaded and re-triggered), 1 unchanged, 6 could not write.
dxb_radio_udev_write() {
  if [[ ${DXB_RADIO_EVENT_QUEUE:-off} == on ]]; then
    declare -F dxb_with_update_read_lock dxb_radio_event_protocol_ready >/dev/null \
      || { echo 'compatible radio event coordination is unavailable' >&2; return 6; }
    dxb_with_update_read_lock _dxb_radio_udev_write "$1"
  else
    _dxb_radio_udev_write "$1"
  fi
}

_dxb_radio_udev_write() {
  if [[ ${DXB_RADIO_EVENT_QUEUE:-off} == on ]]; then dxb_radio_event_protocol_ready || return 6; fi
  local content
  content=$(dxb_radio_udev_rules "$1") || return 6
  mkdir -p "$(dirname "$DXB_UDEV_RULES_FILE")" 2> /dev/null
  if dxb_write_if_changed "$DXB_UDEV_RULES_FILE" "$content" 644; then
    [[ $(< "$DXB_UDEV_RULES_FILE") == "$content" ]] || { dxb_error "could not write $DXB_UDEV_RULES_FILE"; return 6; }
    dxb_info "udev rules written to $DXB_UDEV_RULES_FILE"
    "$DXB_UDEVADM" control --reload || dxb_warn "udevadm control --reload failed"
    "$DXB_UDEVADM" trigger --action=add --subsystem-match=sound --subsystem-match=tty --subsystem-match=hidraw || dxb_warn "udevadm trigger failed"
    return 0
  fi
  return 1
}

dxb_radio_modprobe_install() {
  local content
  content=$(< "$DXB_TEMPLATES/dxberry-audio.conf") || return 6
  mkdir -p "$(dirname "$DXB_MODPROBE_FILE")" 2> /dev/null
  if dxb_write_if_changed "$DXB_MODPROBE_FILE" "$content" 644; then
    [[ $(< "$DXB_MODPROBE_FILE") == "$content" ]] || return 6
    dxb_info "ALSA slot pinning installed ($DXB_MODPROBE_FILE; takes effect at next boot)"
    return 0
  fi
  return 1
}

# Publish named capture devices for managed and operator-created Graywolf channels.
# Radio IDs and rigctld ports are unique in the registry. A per-radio IPC key
# prevents dsnoop from sharing the capture buffer across two sound cards.
dxb_radio_aprs_pcm_config() {
  local file=${DXB_APRS_PCM_FILE:-/etc/alsa/conf.d/91-dxberry-aprs.conf} content
  content=$(jq -r '.radios | to_entries | sort_by(.key)[] | select(.value.audio != null and .value.aprs_capture == "buffered")
    | "pcm.dxberry_aprs_\(.key) {",
      "    type dsnoop",
      "    ipc_key \(.value.rigctld_port + 42800000)",
      "    ipc_key_add_uid true",
      "    ipc_perm 0600",
      "    slave {",
      "        pcm \"hw:CARD=\(.key | ascii_upcase),DEV=0\"",
      "        format S16_LE",
      "        rate 48000", "        channels 1",
      "        period_time 0", "        period_size 1024", "        buffer_size 16384",
      "    }",
      "    hint { show on description \"DXBerry buffered APRS input (\(.key))\" }",
      "}"' <<< "$DXB_RADIOS") || return 6
  if [[ -z $content ]]; then
    [[ ! -e $file ]] || rm -f -- "$file" || return 6
    return 0
  fi
  mkdir -p "${file%/*}" || return 6
  dxb_write_if_changed "$file" "$content" 644
  [[ -f $file && $(< "$file") == "$content" ]] || { dxb_error "Could not save APRS capture devices"; return 6; }
}
