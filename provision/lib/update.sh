#!/bin/bash
# shellcheck shell=bash
# Updates (console spec section 11): what is installed against what is out, cached for six hours,
# and the jobs that update Graywolf, DXBerry and the system packages (Task 3).

: "${DXB_RUN_DIR:=/run/dxberry}"
: "${DXB_UPDATE_CACHE:=$DXB_STATE_DIR/update-check.json}"
: "${DXB_UPDATE_CONF:=$DXB_STATE_DIR/update.conf}"
: "${DXB_UPDATE_TTL_S:=21600}"
# an answer in which a part could not be read (offline, GitHub down) is kept only this long
: "${DXB_UPDATE_ERROR_TTL_S:=900}"
: "${DXB_UPDATE_API:=https://api.github.com/repos/Dustpan95/DXBerry-Pi/releases?per_page=30}"
: "${DXB_UPDATE_CURL:=curl}"
: "${DXB_DPKG:=dpkg}"
: "${DXB_APT_GET:=apt-get}"
: "${DXB_DPKG_CMD:=dpkg}"
: "${DXB_OPT:=/opt/dxberry}"
: "${DXB_RELEASE_FILE:=/etc/dxberry-release}"
: "${DXB_DIETPI_DIR:=/boot/dietpi}"
: "${DXB_REBOOT_FLAG:=/run/reboot-required}"

# dxb_update_newer A B: 0 when version B is newer than A. dpkg's ordering, with the first "-"
# written as "~" so a release candidate sorts before its release (0.3.0-rc4 < 0.3.0).
dxb_update_newer() {
  local a=${1#v} b=${2#v}
  [[ -n $b ]] || return 1
  [[ -n $a ]] || return 0
  # the backslash matters: an unescaped ~ in the replacement is tilde-expanded to $HOME
  "$DXB_DPKG" --compare-versions "${a/-/\~}" lt "${b/-/\~}" 2> /dev/null
}

dxb_update_prereleases() {
  local v
  v=$(sed -n 's/^PRERELEASES=//p' "$DXB_UPDATE_CONF" 2> /dev/null | head -1)
  [[ $v == on ]] && echo on || echo off
}

# dxb_update_set_prereleases on|off: 0 written, 2 not on/off, 6 not written.
dxb_update_set_prereleases() {
  [[ $1 == on || $1 == off ]] || return 2
  mkdir -p "$(dirname "$DXB_UPDATE_CONF")" 2> /dev/null
  dxb_write_if_changed "$DXB_UPDATE_CONF" "PRERELEASES=$1" 644 > /dev/null 2>&1
  [[ $(dxb_update_prereleases) == "$1" ]] || return 6
}

# _dxb_update_fetch URL: the body, quickly (a check must not hang on a slow network).
_dxb_update_fetch() { "$DXB_UPDATE_CURL" -fsSL --connect-timeout 10 --max-time 30 -H 'Accept: application/vnd.github+json' "$1"; }

# dxb_update_graywolf_info: installed and latest Graywolf, and the dxberry.txt pin (DXB_CFG loaded).
dxb_update_graywolf_info() {
  local installed latest sums line pin=${DXB_CFG[GRAYWOLF_VERSION]:-}
  installed=$(dxb_gw_installed_version)
  sums=$("$DXB_CURL" -fsSL --connect-timeout 10 --max-time 30 "$(dxb_gw_release_base)/checksums.txt" 2> /dev/null) || return 1
  line=$(printf '%s\n' "$sums" | dxb_gw_pick_deb "${DXB_DPKG_ARCH:-$(dpkg --print-architecture)}")
  latest=$(sed -nE 's/^[^ ]+ graywolf_([0-9.]+)_.*/\1/p' <<< "$line")
  [[ -n $latest ]] || return 1
  jq -cn --arg i "$installed" --arg l "$latest" --arg p "$pin" \
    --argjson u "$([[ -z $pin ]] && dxb_update_newer "$installed" "$latest" && echo true || echo false)" \
    '{installed: $i, latest: $l, pinned: (if $p == "" then null else $p end), update: $u}'
}

# dxb_update_dxberry_info: the installed DXBerry and the newest release that carries an update file
# (pre-releases only when switched on). "Newest" is the highest version among the candidates, not
# GitHub's listing order (creation date): a back-port or re-tag could be listed first but be
# numbered lower, and must not hide the real latest release. What is installed is the tree in
# $DXB_OPT (its VERSION); /etc/dxberry-release gives the commit, and the version only when VERSION
# cannot be read.
dxb_update_dxberry_info() {
  local installed='' commit pre releases candidates pick='' latest='' c cl
  [[ -r $DXB_OPT/VERSION ]] && installed=$(head -1 "$DXB_OPT/VERSION" 2> /dev/null)
  [[ -n $installed ]] || installed=$(sed -n 's/^DXBERRY_VERSION=//p' "$DXB_RELEASE_FILE" 2> /dev/null | head -1)
  commit=$(sed -n 's/^DXBERRY_COMMIT=//p' "$DXB_RELEASE_FILE" 2> /dev/null | head -1)
  pre=$(dxb_update_prereleases)
  releases=$(_dxb_update_fetch "$DXB_UPDATE_API" 2> /dev/null) || return 1
  jq -e 'type == "array"' <<< "$releases" > /dev/null 2>&1 || return 1
  candidates=$(jq -c --arg pre "$pre" '
    [.[] | select(.draft | not) | select($pre == "on" or (.prerelease | not))
     | . as $r
     | ([$r.assets[] | select(.name | test("^dxberry-pi-[A-Za-z0-9.~+-]+\\.tar\\.gz$"))] | .[0]) as $t
     | select($t != null)
     | ([$r.assets[] | select(.name == ($t.name + ".sha256"))] | .[0]) as $s
     | select($s != null)
     | {latest: ($r.tag_name | ltrimstr("v")), prerelease: $r.prerelease, url: $t.browser_download_url,
        sha_url: $s.browser_download_url, name: $t.name}]' <<< "$releases")
  while IFS= read -r c; do
    [[ -n $c ]] || continue
    cl=$(jq -r '.latest' <<< "$c")
    if dxb_update_newer "$latest" "$cl"; then pick=$c; latest=$cl; fi
  done < <(jq -c '.[]' <<< "$candidates")
  [[ -n $pick ]] || pick='{"latest": null, "prerelease": false, "url": null, "sha_url": null, "name": null}'
  jq -c --arg i "$installed" --arg c "$commit" --argjson p "$([[ $pre == on ]] && echo true || echo false)" \
    --argjson u "$([[ -n $latest ]] && dxb_update_newer "$installed" "$latest" && echo true || echo false)" \
    '{installed: $i, commit: $c} + . + {update: $u, include_prereleases: $p}' <<< "$pick"
}

# DietPi resolves its configured update channel, compatible releases and live
# patches itself. Its checker can exit zero after a network failure, so require
# both version lines from this invocation before reporting a successful check.
_dxb_update_dietpi_probe() {
  local report installed latest pending=false patches=false
  report=$(LC_ALL=C G_INTERACTIVE=0 timeout 90 "$DXB_DIETPI_DIR/dietpi-update" 2 9>&- </dev/null 2>&1) || return 1
  installed=$(sed -nE 's/^.*Current version[[:space:]]*: v([0-9]+\.[0-9]+\.[0-9]+)$/\1/p' <<< "$report")
  latest=$(sed -nE 's/^.*Latest version[[:space:]]*: v([0-9]+\.[0-9]+\.[0-9]+)$/\1/p' <<< "$report")
  [[ -n $installed && -n $latest && $latest != *$'\n'* && $installed != *$'\n'* ]] || return 1
  if grep -Eq "^G_LIVE_PATCH_STATUS\[[0-9]+\]='not applied'$" "$DXB_DIETPI_DIR/.version"; then patches=true; fi
  if [[ $patches == true ]] || dxb_update_newer "$installed" "$latest"; then pending=true; fi
  jq -cn --arg i "$installed" --arg l "$latest" --argjson p "$patches" --argjson u "$pending" \
    '{installed:$i, latest:$l, patches:$p, update:$u}'
}

# Hold the same lock for a check and the entire check/apply/verify sequence.
# Mode 1 can reboot during DietPi first-run setup; only use it on a set-up Pi.
dxb_update_dietpi() (
  local action=$1 info stage unit rc=0 sc=${DXB_SYSTEMCTL:-systemctl}
  local -a console=()
  if [[ ! -e $DXB_DIETPI_DIR/.version && ! -e $DXB_DIETPI_DIR/dietpi-update ]]; then
    [[ $action != check ]] || echo null
    return 0
  fi
  [[ -x $DXB_DIETPI_DIR/dietpi-update && -r $DXB_DIETPI_DIR/.version ]] || return 1
  read -r stage < "$DXB_DIETPI_DIR/.install_stage" && [[ $stage == 2 ]] || return 1
  mkdir -p "$DXB_RUN_DIR" && exec 9>"$DXB_RUN_DIR/dietpi-update.lock" || return 1
  if [[ $action == check ]]; then
    flock -n 9 || return 1
    _dxb_update_dietpi_probe
    return $?
  fi
  flock -w 100 9 || return 1
  echo "Checking DietPi for system updates"
  info=$(_dxb_update_dietpi_probe) || return 1
  if [[ $(jq -r .update <<< "$info") == false ]]; then
    echo "DietPi $(jq -r .installed <<< "$info") is current"
    return 0
  fi
  echo "Updating DietPi $(jq -r .installed <<< "$info") to $(jq -r .latest <<< "$info") and applying available live patches"
  # DietPi stops managed services, including nginx. Restore access to the
  # job output even when DietPi exits before its normal service restart.
  for unit in dxberryd.service nginx.service; do
    if "$sc" is-active --quiet "$unit"; then console+=("$unit"); fi
  done
  G_INTERACTIVE=0 DEBIAN_FRONTEND=noninteractive DISPLAY='' "$DXB_DIETPI_DIR/dietpi-update" 1 9>&- </dev/null || rc=1
  for unit in "${console[@]}"; do
    "$sc" is-active --quiet "$unit" || "$sc" start "$unit" || { echo "Could not restore $unit" >&2; rc=1; }
  done
  if [[ ! -d /lib/modules/$(uname -r) ]]; then
    printf '*** System restart required ***\n' > "$DXB_REBOOT_FLAG" || return 1
  fi
  (( rc == 0 )) || return 1
  info=$(_dxb_update_dietpi_probe) && jq -e '.update == false' <<< "$info" >/dev/null || return 1
  echo "Verified DietPi $(jq -r .installed <<< "$info")"
)

# dxb_update_system_info: how many Debian packages an upgrade would change (after apt-get update).
dxb_update_system_info() {
  local sim
  if ! DEBIAN_FRONTEND=noninteractive "$DXB_APT_GET" update -qq -o APT::Update::Error-Mode=any > /dev/null 2>&1; then
    jq -cn '{error:"Package lists could not be refreshed; available updates are unknown"}'
    return 0
  fi
  sim=$("$DXB_APT_GET" -s -o Debug::NoLocking=1 upgrade 2> /dev/null) || return 1
  awk '/^Inst /{ print $2 }' <<< "$sim" | jq -Rsc 'split("\n") | map(select(length > 0)) | {count: length, packages: .[:50]}'
}

# A modem and GUI can advance independently in the same APT repository.
_dxb_update_package_pair() {
  local name=$1 gui=$2 installed=$3 companion current latest next available=false
  companion=$("app_${name}_companion_package") || return 1
  current=$(_dxb_apps_dpkg_version "$companion")
  latest=$(dxb_apps_source_latest "apt:$gui" | jq -er .version) || return 1
  next=$(dxb_apps_source_latest "apt:$companion" | jq -er .version) || return 1
  [[ -n $latest && -n $next ]] || return 1
  if dpkg --compare-versions "$installed" lt "$latest" || [[ -z $current ]] || dpkg --compare-versions "$current" lt "$next"; then available=true; fi
  if [[ $installed != "$current" || $latest != "$next" ]]; then
    installed="UI $installed / modem ${current:-missing}"
    latest="UI $latest / modem $next"
  fi
  jq -cn --arg i "$installed" --arg l "$latest" --argjson u "$available" '{installed:$i,latest:$l,source:"debian",update:$u}'
}

# dxb_update_apps_info: {NAME: {installed, latest, source: "upstream"|"debian", update} | {error}}
# for every installed program except Graywolf (which keeps its own part). A Debian program's
# newest version is the apt candidate (the system part has already run apt-get update, so this
# does not). Other programs resolve their publisher or compatible kit feed.
# The caller supplies true only after its system package check succeeds; no
# argument leaves Debian availability unknown. Upstream checks are independent.
dxb_update_apps_info() {
  local apt_fresh=${1:-false} rows name label src installed latest release available out='{}' e
  declare -F dxb_apps_rows > /dev/null || { echo '{}'; return 0; }
  rows=$(dxb_apps_rows 2> /dev/null) || { echo '{}'; return 0; }
  while IFS=$'\t' read -r name label src; do
    [[ -n $name ]] || continue
    # The interactive program checks both packages together when installed.
    if [[ $name == mercurygw && -n $(_dxb_apps_dpkg_version mercury-ui) ]]; then continue; fi
    installed=$(dxb_apps_version "$name" 2> /dev/null)
    [[ -n $installed ]] || continue
    if [[ $src == apt:* && $apt_fresh != true ]]; then
      e=$(jq -cn --arg i "$installed" --arg m "$label's newest version is unknown because the system package check failed" \
        '{installed:$i,source:"debian",error:$m}')
    elif [[ $src == apt:* ]] && _dxb_apps_has "$name" companion_package; then
      e=$(_dxb_update_package_pair "$name" "${src#apt:}" "$installed") || e=$(jq -cn --arg m "$label's package versions could not be found" '{error:$m}')
    elif release=$(dxb_apps_latest "$name" 2> /dev/null) && latest=$(jq -er '.version | select(length > 0)' <<< "$release"); then
      available=false
      if dxb_apps_upgrade_available "$name" "$src" "$installed" "$latest" "$(jq -r .type <<< "$release")"; then available=true; fi
      e=$(jq -cn --arg i "$installed" --arg l "$latest" --argjson u "$available" --arg s "$([[ $src == apt:* ]] && echo debian || echo upstream)" \
        '{installed: $i, latest: $l, source: $s, update: $u}')
    else
      e=$(jq -cn --arg m "$label's newest version could not be found" '{error: $m}')
    fi
    out=$(jq -c --arg n "$name" --argjson e "$e" '. + {($n): $e}' <<< "$out")
  done < <(jq -r '.[] | select(.name != "graywolf") | [.name, .label, .source] | @tsv' <<< "$rows")
  printf '%s\n' "$out"
}

# dxb_update_rollback_info: .prev is only ever offered when it looks like a complete tree (a
# provisioner, its libraries and a VERSION) - a half-deleted .prev must never be offered or
# swapped in. "updates" says whether .prev still carries dxberry-update, so the page can warn
# that rolling back to a tree without it removes the Updates screen.
dxb_update_rollback_info() {
  local prev=$DXB_OPT.prev v='' a=false upd=false
  if [[ -x $prev/bin/dxberry-provision && -f $prev/lib/common.sh && -f $prev/VERSION ]]; then
    a=true
    v=$(head -1 "$prev/VERSION" 2> /dev/null)
    [[ -f $prev/bin/dxberry-update ]] && upd=true
  fi
  jq -cn --arg v "$v" --argjson a "$a" --argjson u "$upd" \
    '{available: $a, version: (if $a and $v != "" then $v else null end), updates: $u}'
}

# _dxb_update_job_ended_since TIME: 0 when the last update job's result says it finished at or
# after TIME (seconds).
_dxb_update_job_ended_since() {
  local f
  f=$(jq -r '.finished // empty' "$DXB_UPDATE_RESULT" 2> /dev/null)
  [[ $f =~ ^[0-9]+$ ]] && (( f >= $1 ))
}

# dxb_update_check [refresh]: the cached answer while it is younger than DXB_UPDATE_TTL_S (only
# DXB_UPDATE_ERROR_TTL_S when a part of it could not be read), else a fresh one, written to the
# cache - unless an update job is running or finished since this check began: the job drops the
# cache when it ends, and what this check read may be from before it. rollback and
# reboot_required are always worked out now.
dxb_update_check() {
  local now age='' ttl=$DXB_UPDATE_TTL_S j gw dx sy dietpi ap cached_at apt_fresh=false
  now=$(date +%s)
  # Version 3 includes an independent DietPi update check.
  if [[ ${1:-} != refresh && -f $DXB_UPDATE_CACHE ]] && cached_at=$(jq -ser '
    select(length == 1) | .[0] | select(type == "object" and .version == 3)
    | .checked_at | select(type == "number") | tostring | select(test("^[0-9]{1,16}$"))' "$DXB_UPDATE_CACHE" 2>/dev/null); then
    age=$(( now - cached_at ))
    if jq -e '[.graywolf.error, .dxberry.error, .system.error, .dietpi.error] + [(.apps // {})[] | .error] | any(. != null)' "$DXB_UPDATE_CACHE" > /dev/null 2>&1; then
      ttl=$DXB_UPDATE_ERROR_TTL_S
    fi
  fi
  if [[ -n $age ]] && (( age >= 0 && age < ttl )); then
    j=$(jq -c '. + {cached: true}' "$DXB_UPDATE_CACHE")
  else
    dxb_config_load "$(dxb_boot_dir)/dxberry.txt" > /dev/null 2>&1; dxb_config_validate > /dev/null 2>&1
    gw=$(dxb_update_graywolf_info) || gw='{"error":"Graywolf'\''s release list could not be read"}'
    # the error still carries the pre-release setting, so the page's switch shows the real one
    dx=$(dxb_update_dxberry_info) || dx=$(jq -cn --argjson p "$([[ $(dxb_update_prereleases) == on ]] && echo true || echo false)" \
      '{error: "the DXBerry release list could not be read", include_prereleases: $p}')
    sy=$(dxb_update_system_info) || sy='{"error":"apt-get could not simulate an upgrade"}'
    if jq -e '.error == null and (.count | type == "number")' <<< "$sy" >/dev/null 2>&1; then apt_fresh=true; fi
    dietpi=$(dxb_update_dietpi check) || dietpi='{"error":"DietPi could not check for updates. Try Check now again."}'
    ap=$(dxb_update_apps_info "$apt_fresh") || ap='{}'
    j=$(jq -cn --argjson t "$now" --argjson g "$gw" --argjson d "$dx" --argjson s "$sy" --argjson dietpi "$dietpi" --argjson a "$ap" \
      '{version:3, dietpi:$dietpi, checked_at: $t, graywolf: $g, dxberry: $d, system: $s, apps: $a}')
    if ! dxb_update_job_running && ! _dxb_update_job_ended_since "$now"; then
      mkdir -p "$(dirname "$DXB_UPDATE_CACHE")" 2> /dev/null
      dxb_write_if_changed "$DXB_UPDATE_CACHE" "$j" 644 > /dev/null 2>&1
    fi
    j=$(jq -c '. + {cached: false}' <<< "$j")
  fi
  jq -c --argjson r "$(dxb_update_rollback_info)" --argjson rb "$([[ -e $DXB_REBOOT_FLAG ]] && echo true || echo false)" \
    '. + {rollback: $r, reboot_required: $rb}' <<< "$j"
}

# ---- the jobs' work ------------------------------------------------------------------------
: "${DXB_UPDATE_WORK:=$DXB_STATE_DIR/update-work}"
: "${DXB_SBIN:=/usr/local/sbin}"

# dxb_update_run_provision: the installed tree's provisioner, as a settings change runs it: the
# installed libraries, the real provision log, umask 022, Graywolf kept, never a terminal prompt.
dxb_update_run_provision() {
  local cmd=${DXB_UPDATE_PROVISION:-$DXB_OPT/bin/dxberry-provision}
  ( umask 022; DXB_LIB=$DXB_OPT/lib DXB_LOG_FILE=${DXB_PROVISION_LOG:-$DXB_STATE_DIR/provision.log} \
      DXB_GW_UPGRADE=0 DXB_TTY=/dev/null "$cmd" )
}

# dxb_update_release_from_tree DIR: /etc/dxberry-release's DXBERRY_* lines from DIR's RELEASE
# file, or its VERSION and "unknown" for a tree that has none (one the image installed). Every
# other line already in the release file (DIETPI_IMAGE, DIETPI_IMAGE_SHA256 - see
# build/build-image.sh) is kept as-is: this writes only the DXBERRY_* lines, never erases the rest.
dxb_update_release_from_tree() {
  local t=$1 v c=unknown d other record
  v=$(head -1 "$t/VERSION" 2> /dev/null) && [[ -n $v ]] || return 1
  d=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
  if [[ -f $t/RELEASE ]]; then
    c=$(sed -n 's/^DXBERRY_COMMIT=//p' "$t/RELEASE" | head -1); c=${c:-unknown}
    d=$(sed -n 's/^DXBERRY_BUILD_DATE=//p' "$t/RELEASE" | head -1)
  fi
  other=''
  if [[ -e $DXB_RELEASE_FILE ]]; then
    other=$(grep -v '^DXBERRY_' "$DXB_RELEASE_FILE") || [[ $? == 1 ]] || return 1
  fi
  mkdir -p "$(dirname "$DXB_RELEASE_FILE")" || return 1
  record=$(printf 'DXBERRY_VERSION=%s\nDXBERRY_COMMIT=%s\nDXBERRY_BUILD_DATE=%s' "$v" "$c" "$d")
  record+=${other:+$'\n'$other}
  dxb_write_if_changed "$DXB_RELEASE_FILE" "$record" 644 > /dev/null 2>&1 || true
  [[ -f $DXB_RELEASE_FILE && ! -L $DXB_RELEASE_FILE && $(< "$DXB_RELEASE_FILE") == "$record" ]]
}

# dxb_update_link_commands: /usr/local/sbin links for every dxberry-* command in the tree (a newer
# release can add one); dxberry-preboot runs only from the image's first boot and is never linked.
# Also drops a stale link of ours - one that points into "$DXB_OPT/bin/" but whose target no
# longer exists, e.g. dxberry-update after a rollback to a tree that predates it.
dxb_update_link_commands() {
  local f n target
  mkdir -p "$DXB_SBIN" 2> /dev/null
  for f in "$DXB_OPT"/bin/dxberry-*; do
    n=${f##*/}
    [[ -f $f && $n != dxberry-preboot ]] || continue
    ln -sf "$DXB_OPT/bin/$n" "$DXB_SBIN/$n" || dxb_warn "could not link $DXB_SBIN/$n"
  done
  for f in "$DXB_SBIN"/dxberry-*; do
    [[ -L $f ]] || continue
    target=$(readlink "$f")
    [[ $target == "$DXB_OPT/bin/"* && ! -e $target ]] || continue
    rm -f "$f"
  done
}

# dxb_update_apply_graywolf: 6 when dxberry.txt could not even be read (a pin must never be
# ignored) and when the install failed without changing the installed version (nothing changed);
# 8 when the version did change but a later step (the drop-in, the restart) failed.
dxb_update_apply_graywolf() {
  local before after rc=0 install_rc=0 was_active=0
  if ! dxb_config_load "$(dxb_boot_dir)/dxberry.txt" > /dev/null 2>&1; then
    echo "dxberry.txt could not be read; nothing changed" >&2
    return 6
  fi
  dxb_config_validate > /dev/null 2>&1
  if [[ -n ${DXB_CFG[GRAYWOLF_VERSION]:-} ]]; then
    echo "Graywolf is pinned to ${DXB_CFG[GRAYWOLF_VERSION]} in dxberry.txt; nothing to update"
    return 0
  fi
  dxb_program_generation_advance || return 6
  before=$(dxb_gw_installed_version)
  # whether Graywolf ran BEFORE the install decides whether it runs after: the package stops the
  # service while it upgrades and leaves it stopped (a "restart if running" afterwards never brought
  # it back). One stopped on purpose stays stopped.
  systemctl is-active --quiet graywolf.service && was_active=1
  DXB_GW_UPGRADE=1 dxb_gw_install || install_rc=1
  after=$(dxb_gw_installed_version)
  if (( install_rc )) && [[ $before == "$after" ]]; then
    # dpkg stops the old Graywolf before it unpacks, so a failed install can leave it stopped
    if (( was_active )) && ! systemctl is-active --quiet graywolf.service; then
      systemctl start graywolf.service || echo "graywolf.service could not be started again; start it with: sudo systemctl start graywolf" >&2
    fi
    echo "graywolf: ${before:-not installed} -> ${after:-not installed}"
    (( ${#DXB_FAILED_STEPS[@]} )) && printf '  %s\n' "${DXB_FAILED_STEPS[@]}"
    return 6
  fi
  (( install_rc )) && rc=8
  # the position-history drop-in is rebuilt from the new package's own unit (spec 11.2)
  dxb_gw_history_in_ram || rc=8
  if [[ $before != "$after" ]] && (( was_active )); then
    if ! systemctl restart graywolf.service || ! systemctl is-active --quiet graywolf.service; then
      echo "graywolf.service is not running after the update; start it with: sudo systemctl start graywolf" >&2
      rc=8
    fi
  fi
  echo "graywolf: ${before:-not installed} -> ${after:-not installed}"
  (( ${#DXB_FAILED_STEPS[@]} )) && printf '  %s\n' "${DXB_FAILED_STEPS[@]}"
  return $rc
}

# _dxb_update_restart_sessions: after a DXBerry update's setup run, every program session that is
# running restarts: an rc2 session still holds the radio's card with its own private PulseAudio,
# which the radio's sound server (dxberry-audio@) needs; the restarted session gets PULSE_SERVER.
# A session that does not restart is a warning only. Always 0.
_dxb_update_restart_sessions() {
  local sc=${DXB_SYSTEMCTL:-systemctl} u st n=0
  local -a units=()
  while IFS= read -r u; do
    [[ $u == dxberry-screen@*.service ]] || continue
    st=$("$sc" is-active "$u" 2> /dev/null < /dev/null)
    [[ $st == active || $st == activating ]] && units+=("$u")
  done < <("$sc" list-units --all --plain --no-legend 'dxberry-screen@*' 2> /dev/null | awk '{ print $1 }')
  n=${#units[@]}
  (( n )) || return 0
  echo "restarting $n program session(s) for the update"
  for u in "${units[@]}"; do "$sc" restart "$u" > /dev/null 2>&1 || echo "$u did not restart; start it from the Programs page" >&2; done
  return 0
}

# The file descriptor remains held through the tree swap/setup and closes with
# the apply subshell. Reconciliation takes shared locks on this file and the
# legacy job-start lock; it cannot resume acquisition during an update.
_dxb_update_program_release_guard() {
  local target=$1 lock=$DXB_RUN_DIR/native-release.lock
  mkdir -p "$DXB_RUN_DIR" || return 6
  command -v flock > /dev/null 2>&1 || { echo "flock is required for release coordination" >&2; return 6; }
  ( umask 077; : >> "$lock" ) || return 6
  exec 5>> "$lock" || return 6
  command flock -w 5 5 || { echo "native program release reconciliation is busy; retry later" >&2; return 6; }
  # A legacy source with no inventory cannot own a native route. New native
  # publishers declare the bundle protocol; missing retained state never repairs
  # itself, and a configured source must use its root preflight command.
  if [[ ! -f $DXB_OPT/share/wsjtx-native-protocol && ! -e $DXB_STATE_DIR/station/wsjtx && ! -e $DXB_STATE_DIR/station/wsjtx-release ]] \
    && ! grep -qs '"wsjtx_routing_approval"' "$DXB_STATE_DIR/station/radios/"*.json; then return 0; fi
  if [[ ! -x $DXB_OPT/bin/dxberryd ]] || ! "$DXB_OPT/bin/dxberryd" -state "$DXB_STATE_DIR/station" \
    -program-run "${DXB_PROGRAM_RUN:-$DXB_RUN_DIR/station-programs}" -program-release-run "$DXB_RUN_DIR" -wsjtx-release check -wsjtx-release-target "$target" 5>&-; then
    echo "the release tree was not changed; native routes must be restored and retained release state reconciled before retrying" >&2
    return 6
  fi
}

# A tree swap cannot retire the experimental queue yet. Require positive
# absence of its known producers, retained work, fragments and manager units.
# This is a refusal guard, not a quiescence or free-radio verifier.
_dxb_update_radio_event_guard() {
  local unit_dir=${DXB_SYSTEMD_DIR:-/etc/systemd/system} queue=$DXB_RUN_DIR/radio-events
  local rules=${DXB_UPDATE_RADIO_RULES_FILE:-${DXB_UDEV_RULES_FILE:-/etc/udev/rules.d/70-dxberry-radio.rules}}
  local unit path out line loads active jobs sc=${DXB_SYSTEMCTL:-systemctl} grc
  if [[ ${DXB_RADIO_EVENT_QUEUE:-off} == on ]]; then
    echo 'radio event queue opt-in must be retired before changing the release tree' >&2; return 6
  fi
  for unit in dxberry-radio-reconcile.service dxberry-radio-reconcile.path dxberry-radio-reconcile.timer; do
    for path in "$unit_dir/$unit" "$unit_dir/$unit.d"; do
      if [[ -e $path || -L $path ]]; then
        echo 'radio event queue configuration must be retired before changing the release tree' >&2; return 6
      fi
    done
  done
  if [[ -e $rules || -L $rules ]]; then
    [[ -f $rules && ! -L $rules ]] || { echo 'radio producer configuration is unavailable' >&2; return 6; }
    case $(stat -c '%u:%h:%a' "$rules") in 0:1:600|0:1:640|0:1:644) ;; *) echo 'unsafe radio producer configuration' >&2; return 6 ;; esac
    grep -q 'dxberry-radio-event' "$rules"; grc=$?
    if (( grc != 1 )); then echo 'radio event producer needs retirement or its configuration could not be read' >&2; return 6; fi
  fi
  if [[ -e $queue || -L $queue ]]; then
    [[ -d $queue && ! -L $queue && $(stat -c '%u:%a' "$queue") == 0:700 ]] \
      || { echo 'radio event queue state is unavailable' >&2; return 6; }
    if ! (
      shopt -s nullglob dotglob
      for path in "$queue"/*; do
        [[ ${path##*/} == marks && -d $path && ! -L $path && $(stat -c '%u:%a' "$path") == 0:700 ]] || exit 1
        local children=("$path"/*)
        (( ${#children[@]} == 0 )) || exit 1
      done
    ); then echo 'retained radio event work or consumer history needs retirement before changing the release tree' >&2; return 6; fi
  fi
  for unit in dxberry-radio-reconcile.service dxberry-radio-reconcile.path dxberry-radio-reconcile.timer; do
    out=$("$sc" show --no-pager --property=LoadState --property=ActiveState --property=Job -- "$unit" 2>/dev/null) \
      || { echo 'radio event manager state is unavailable; release tree unchanged' >&2; return 6; }
    loads=0; active=0; jobs=0
    while IFS= read -r line; do
      case $line in
        LoadState=not-found) loads=$((loads+1)) ;;
        ActiveState=inactive) active=$((active+1)) ;;
        Job=) jobs=$((jobs+1)) ;;
        *) echo 'radio event unit is loaded or its manager state is unknown; retire it before changing the release tree' >&2; return 6 ;;
      esac
    done <<< "$out"
    (( loads == 1 && active == 1 && jobs == 1 )) || { echo 'radio event manager reply is incomplete or ambiguous' >&2; return 6; }
  done
}

dxb_update_apply_dxberry() (
  local info url sha_url name latest dl want new=$DXB_OPT.new prev=$DXB_OPT.prev old=$DXB_OPT.old had_old=0
  _dxb_update_radio_event_guard || return 6
  info=$(dxb_update_dxberry_info) || { echo "the DXBerry release list could not be read; nothing changed" >&2; return 6; }
  if [[ $(jq -r '.update' <<< "$info") != true ]]; then echo "DXBerry $(jq -r '.installed' <<< "$info") is the newest; nothing to update"; return 0; fi
  url=$(jq -r '.url' <<< "$info"); sha_url=$(jq -r '.sha_url' <<< "$info"); name=$(jq -r '.name' <<< "$info"); latest=$(jq -r '.latest' <<< "$info")
  dl=$DXB_UPDATE_WORK/download
  rm -rf "$dl"; ( umask 077; mkdir -p "$dl" ) || { echo "could not create $dl" >&2; rm -rf "$dl"; return 6; }
  echo "downloading $name"
  # shellcheck disable=SC2015  # intentional: either curl failing falls through to the one error block
  "$DXB_UPDATE_CURL" -fsSL --connect-timeout 15 --max-time 900 -o "$dl/$name" "$url" \
    && "$DXB_UPDATE_CURL" -fsSL --connect-timeout 15 --max-time 60 -o "$dl/$name.sha256" "$sha_url" \
    || { echo "the download failed; nothing changed" >&2; rm -rf "$dl"; return 6; }
  want=$(awk '{ print $1; exit }' "$dl/$name.sha256")
  if [[ ! $want =~ ^[0-9a-f]{64}$ || $(sha256sum "$dl/$name" | cut -d' ' -f1) != "$want" ]]; then
    echo "the update file does not match its checksum; nothing changed" >&2; rm -rf "$dl"; return 6
  fi
  rm -rf "$new"
  if ! mkdir -p "$new"; then echo "could not create $new" >&2; rm -rf "$new" "$dl"; return 6; fi
  if ! tar -xzf "$dl/$name" -C "$new" --strip-components=1 --no-same-owner \
    || [[ ! -x $new/bin/dxberry-provision || ! -f $new/VERSION || ! -f $new/lib/common.sh ]]; then
    echo "the update file is incomplete; nothing changed" >&2; rm -rf "$new" "$dl"; return 6
  fi
  chmod 755 "$new" 2> /dev/null || true
  if [[ $(head -1 "$new/VERSION" 2> /dev/null) != "$latest" ]]; then
    echo "the update file's VERSION does not match release $latest; nothing changed" >&2; rm -rf "$new" "$dl"; return 6
  fi
  rm -rf "$dl"
  chown -R 0:0 "$new" 2> /dev/null || true
  _dxb_update_radio_event_guard || { rm -rf "$new"; return 6; }
  dxb_program_generation_advance || { rm -rf "$new"; return 6; }
  _dxb_update_program_release_guard "$new" || { rm -rf "$new"; return 6; }
  # the new tree's files reach the disk before a rename can make it the live one: otherwise a power
  # cut could keep the renames but lose the files' contents (ext4 commits them separately)
  sync
  # the previous tree is renamed aside, never deleted in place, so a failed swap can always put
  # everything back - a WiFi-only Pi must never end up without a working $DXB_OPT
  [[ -e $prev ]] && rm -rf "$old"
  # once begun, the renames run to the end: a TERM (a restart from the Power card), INT or HUP
  # between two of them would leave no $DXB_OPT. Ignored, not trapped, so each mv ignores them too;
  # given back on every way out of the sequence below (dxberry-netwatch's unit covers a power cut).
  trap '' TERM INT HUP
  if [[ -e $prev ]]; then
    if ! mv -T "$prev" "$old"; then echo "could not move $prev aside; nothing changed" >&2; rm -rf "$new"; trap - TERM INT HUP; return 6; fi
    had_old=1
  fi
  # the tree about to become .prev carries its own real version/commit/date forward, so a later
  # rollback never reports "unknown" for a tree the image itself installed (no RELEASE of its own)
  if [[ ! -f $DXB_OPT/RELEASE ]]; then
    if ! grep '^DXBERRY_' "$DXB_RELEASE_FILE" 2> /dev/null > "$DXB_OPT/RELEASE.dxbtmp"; then rm -f "$DXB_OPT/RELEASE.dxbtmp"; fi
    [[ -s $DXB_OPT/RELEASE.dxbtmp ]] && mv -T "$DXB_OPT/RELEASE.dxbtmp" "$DXB_OPT/RELEASE"
    rm -f "$DXB_OPT/RELEASE.dxbtmp"
  fi
  if ! mv -T "$DXB_OPT" "$prev"; then
    echo "could not move $DXB_OPT aside; nothing changed" >&2
    rm -rf "$new"
    if (( had_old )) && ! mv -T "$old" "$prev"; then echo "could not restore the previous DXBerry at $prev (it is at $old)" >&2; fi
    trap - TERM INT HUP
    return 6
  fi
  if ! mv -T "$new" "$DXB_OPT"; then
    echo "could not put the new tree in place; nothing changed" >&2
    rm -rf "$new"
    if ! mv -T "$prev" "$DXB_OPT"; then echo "could not restore $DXB_OPT (the previous tree is at $prev)" >&2; fi
    if (( had_old )) && [[ -e $old ]] && ! mv -T "$old" "$prev"; then echo "could not restore the previous DXBerry at $prev (it is at $old)" >&2; fi
    trap - TERM INT HUP
    return 6
  fi
  sync
  trap - TERM INT HUP
  rm -rf "$old"
  dxb_update_link_commands
  if ! dxb_update_release_from_tree "$DXB_OPT"; then
    # 8, never 6: the swap itself succeeded - the new tree is in place (the check reads what is
    # installed from its VERSION, so it is not offered again) and only the record in the release
    # file, which the About card and dxberry-status show, is behind; the setup run is skipped
    echo "$DXB_RELEASE_FILE does not match the new release record; treating the update as failed" >&2
    return 8
  fi
  echo "DXBerry $(head -1 "$prev/VERSION" 2> /dev/null) -> $(head -1 "$DXB_OPT/VERSION"); running the setup"
  dxb_update_run_provision || { echo "the setup run reported failed steps" >&2; return 8; }
  _dxb_update_restart_sessions
  return 0
)

# dxb_update_station_teardown: a tree that predates the station app (no bin/dxberryd) has no web
# page of its own to put on 443 and 80, and the station would keep them: stop and remove the
# dxberryd unit and the station's nginx site so the restored tree's setup (Cockpit's, in 0.4.x)
# can take the ports. Every step is best effort; a missing unit or site is not a problem.
: "${DXB_SYSTEMCTL:=systemctl}"
: "${DXB_NGINX:=nginx}"
: "${DXB_NGINX_DIR:=/etc/nginx}"
: "${DXB_SYSTEMD_DIR:=/etc/systemd/system}"
: "${DXB_STATION_UNIT:=dxberryd.service}"
dxb_update_station_teardown() {
  "$DXB_SYSTEMCTL" disable --now "$DXB_STATION_UNIT" > /dev/null 2>&1
  rm -f "$DXB_SYSTEMD_DIR/$DXB_STATION_UNIT"
  "$DXB_SYSTEMCTL" daemon-reload > /dev/null 2>&1
  rm -f "$DXB_NGINX_DIR/sites-enabled/dxberry-dxberry.conf" "$DXB_NGINX_DIR/sites-available/dxberry-dxberry.conf"
  if "$DXB_SYSTEMCTL" is-active --quiet nginx > /dev/null 2>&1; then
    if "$DXB_NGINX" -t > /dev/null 2>&1; then "$DXB_SYSTEMCTL" reload nginx > /dev/null 2>&1 || dxb_warn "nginx could not reload after the station site was removed"
    else dxb_warn "nginx -t rejected the configuration after the station site was removed"; fi
  fi
  return 0
}

dxb_update_apply_rollback() (
  local prev=$DXB_OPT.prev next=$DXB_OPT.next had_audio=0 audio_gone=0 prc=0
  if [[ ! -x $prev/bin/dxberry-provision || ! -f $prev/lib/common.sh || ! -f $prev/VERSION ]]; then
    echo "there is no earlier DXBerry to go back to" >&2
    return 6
  fi
  _dxb_update_radio_event_guard || return 6
  dxb_program_generation_advance || return 6
  _dxb_update_program_release_guard "$prev" || return 6
  _dxb_update_radio_event_guard || return 6
  [[ -e $DXB_OPT/bin/dxberry-audio ]] && had_audio=1
  rm -rf "$next"
  sync
  # the same swap as an update's (dxb_update_apply_dxberry): TERM, INT and HUP ignored until the
  # renames are done, given back on every way out
  trap '' TERM INT HUP
  if ! mv -T "$DXB_OPT" "$next"; then echo "could not move $DXB_OPT aside; nothing changed" >&2; trap - TERM INT HUP; return 6; fi
  if ! mv -T "$prev" "$DXB_OPT"; then
    echo "could not put the earlier tree back; nothing changed" >&2
    if ! mv -T "$next" "$DXB_OPT"; then echo "could not restore $DXB_OPT (the current tree is at $next)" >&2; fi
    trap - TERM INT HUP
    return 6
  fi
  if ! mv -T "$next" "$prev"; then dxb_warn "the newer DXBerry stays at $next"; fi
  sync
  trap - TERM INT HUP
  dxb_update_link_commands
  if ! dxb_update_release_from_tree "$DXB_OPT"; then
    echo "$DXB_RELEASE_FILE does not match the restored release record; treating the rollback as failed" >&2
    return 8
  fi
  if [[ ! -e $DXB_OPT/bin/dxberryd ]]; then
    echo "the earlier DXBerry has no station app; removing it so the earlier web page can take over"
    dxb_update_station_teardown
  fi
  # the earlier tree predates the radios' sound servers (dxberry-audio@): they would keep the cards
  # its programs open (a private PulseAudio, or the raw card), so they stop now, and the running
  # sessions restart on the restored runner after its setup (also after a setup with failed steps:
  # stopping the servers took those sessions' sound away)
  if (( had_audio )) && [[ ! -e $DXB_OPT/bin/dxberry-audio ]]; then
    echo "the earlier DXBerry has no radio sound servers; stopping them so its programs get the sound cards"
    "${DXB_SYSTEMCTL:-systemctl}" stop 'dxberry-audio@*' > /dev/null 2>&1 < /dev/null \
      || dxb_warn "could not stop the radios' sound servers (dxberry-audio@); restart the Pi if a program cannot open its sound card"
    audio_gone=1
  fi
  echo "DXBerry back to $(head -1 "$DXB_OPT/VERSION"); running the setup"
  dxb_update_run_provision || prc=1
  (( audio_gone )) && _dxb_update_restart_sessions
  (( prc )) && { echo "the setup run reported failed steps" >&2; return 8; }
  return 0
)

# dxb_update_apply_system: dpkg --configure -a (heals an interrupted install) then apt-get update
# and upgrade, never asking (keeps changed config files) and waiting out a concurrent apt/dpkg
# lock instead of failing at once. 6 when preparation fails before upgrade (configure, refresh
# or simulation), 8 when the upgrade itself failed partway through. Repairing an interrupted
# dpkg configuration can itself change state. A kernel or firmware package is used only after a
# restart, so once one is upgraded the restart flag is written (as the provisioner writes it).
dxb_update_apply_system() {
  local pkgs sim p restart=0
  dxb_program_generation_advance || return 6
  DEBIAN_FRONTEND=noninteractive "$DXB_DPKG_CMD" --configure -a --force-confdef --force-confold \
    || { echo "dpkg --configure -a failed" >&2; return 6; }
  DEBIAN_FRONTEND=noninteractive "$DXB_APT_GET" update -o APT::Update::Error-Mode=any -o DPkg::Lock::Timeout=120 \
    || { echo "apt-get update failed" >&2; return 6; }
  # what the upgrade will change, read as dxb_update_system_info reads it
  sim=$("$DXB_APT_GET" -s -o Debug::NoLocking=1 upgrade 2> /dev/null) \
    || { echo "apt-get could not simulate an upgrade" >&2; return 6; }
  pkgs=$(awk '/^Inst /{ print $2 }' <<< "$sim")
  DEBIAN_FRONTEND=noninteractive "$DXB_APT_GET" -y --no-install-recommends \
    -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold upgrade -o DPkg::Lock::Timeout=120 \
    || { echo "apt-get upgrade failed" >&2; return 8; }
  for p in $pkgs; do
    case $p in linux-image-*|raspi-firmware|raspberrypi-kernel*|raspberrypi-bootloader*|firmware-*) restart=1 ;; esac
  done
  if (( restart )); then
    printf '*** System restart required ***\n' > "$DXB_REBOOT_FLAG" 2> /dev/null || true
    echo "a restart is needed to use the new kernel or firmware"
  fi
  _dxb_update_restart_upgraded_programs "$pkgs" || return 8
  dxb_update_dietpi apply || { echo "Debian package upgrade finished. DietPi could not complete or verify its update. Check the job output and retry System updates." >&2; return 8; }
  return 0
}

# ---- one program's update ------------------------------------------------------------------
# _dxb_update_app_sessions NAME: the units of NAME's running sessions, one per line. A session
# that is still starting counts as running. A radio the record no longer names is found through
# systemd's own list.
_dxb_update_app_sessions() {
  local name=$1 sc=${DXB_SYSTEMCTL:-systemctl} u st r
  local -a names=("$name")
  if [[ $name == mercury || $name == mercurygw ]]; then names=(mercury mercurygw); fi
  if [[ -f ${DXB_RADIOS_FILE:-} ]] && declare -F dxb_radio_load > /dev/null; then dxb_radio_load > /dev/null 2>&1 || true; fi
  while IFS= read -r u; do
    [[ -n $u ]] || continue
    st=$("$sc" is-active "$u" 2> /dev/null)
    [[ $st == active || $st == activating ]] && printf '%s\n' "$u"
  done < <({
    for name in "${names[@]}"; do
      if [[ -n ${DXB_RADIOS:-} ]]; then
        for r in $(jq -r '.radios | keys[]' <<< "$DXB_RADIOS" 2> /dev/null); do dxb_app_session_unit "$name" "$r"; done
      fi
      "$sc" list-units --all --plain --no-legend "dxberry-screen@$name-*" 2> /dev/null | awk '{ print $1 }'
    done
  } | sort -u)
  return 0
}

# _dxb_update_sessions_start NAME LABEL UNIT...: start each unit again and wait for it
# (dxb_app_session_start waits up to DXB_SESSION_WAIT_S, 30 s). 8 when one does not come back,
# named in the output with its radio.
_dxb_update_sessions_start() {
  local label=$2 u s radio rc=0
  shift 2
  for u in "$@"; do
    s=${u#dxberry-screen@}; s=${s%.service}; radio=${s#*-}
    dxb_app_session_start "${s%%-*}" "$radio" > /dev/null || { echo "$label did not start again on $radio" >&2; rc=8; }
  done
  return $rc
}

# _dxb_update_restart_upgraded_programs PACKAGES: after a system upgrade, restart the running
# sessions of every Debian-sourced program whose package was upgraded (apt replaces the files
# under a running program without harm; the new version runs from the restart). 8 when one does
# not come back.
_dxb_update_restart_upgraded_programs() {
  local pkgs=" ${1//$'\n'/ } " rows name label pkg rc=0 sc=${DXB_SYSTEMCTL:-systemctl} u
  local -a units
  declare -F dxb_apps_rows > /dev/null || return 0
  rows=$(dxb_apps_rows 2> /dev/null) || return 0
  while IFS=$'\t' read -r name label pkg; do
    # The mercury row restarts both owners for either shared package.
    [[ $name != mercurygw && -n $name && ( $pkgs == *" $pkg "* || ( $name == mercury && $pkgs == *" mercury "* ) ) ]] || continue
    mapfile -t units < <(_dxb_update_app_sessions "$name")
    (( ${#units[@]} )) || continue
    echo "restarting $label"
    for u in "${units[@]}"; do "$sc" stop "$u" > /dev/null 2>&1; done
    _dxb_update_sessions_start "$name" "$label" "${units[@]}" || rc=8
  done < <(jq -r '.[] | select(.source | startswith("apt:")) | [.name, .label, (.source | ltrimstr("apt:"))] | @tsv' <<< "$rows")
  return $rc
}

# _dxb_update_app_rescue: start every remembered session (DXB_UPDATE_APP_UNITS) that is not running.
# The trap of a killed update job: no waiting, a plain start.
DXB_UPDATE_APP_UNITS=''
_dxb_update_app_rescue() {
  local sc=${DXB_SYSTEMCTL:-systemctl} u st
  for u in $DXB_UPDATE_APP_UNITS; do
    st=$("$sc" is-active "$u" 2> /dev/null)
    [[ $st == active || $st == activating ]] || "$sc" start "$u" > /dev/null 2>&1
  done
  return 0
}

# dxb_update_apply_app NAME: update one program. Its running sessions are stopped, the install
# path of Task 3 puts the newer version in (dxb_apps_install NAME update: apt --only-upgrade for a
# Debian program, download / checksum / place for an upstream one), and the sessions are started
# again and waited for. 0 ok, 6 nothing replaced (the sessions are started again), 8 installed but
# a session did not come back (named in the output).
dxb_update_apply_app() {
  local name=$1 row label rc sc=${DXB_SYSTEMCTL:-systemctl} u
  local -a units
  if [[ $name == graywolf ]]; then echo "Graywolf is updated on its own (the Graywolf update above), not here" >&2; return 6; fi
  row=$(dxb_apps_row "$name") || { echo "there is no program called $name" >&2; return 6; }
  label=$(jq -r .label <<< "$row")
  dxb_apps_installed "$name" || { echo "$label is not installed; nothing to update" >&2; return 6; }
  dxb_program_generation_advance || return 6
  mapfile -t units < <(_dxb_update_app_sessions "$name")
  if (( ${#units[@]} )); then
    echo "stopping $label"
    # a job that is killed from here on must not leave the program stopped
    DXB_UPDATE_APP_UNITS="${units[*]}"
    trap '_dxb_update_app_rescue' EXIT
    trap '_dxb_update_app_rescue; exit 143' TERM
    trap '_dxb_update_app_rescue; exit 130' INT
    for u in "${units[@]}"; do "$sc" stop "$u" > /dev/null 2>&1; done
  fi
  dxb_apps_install "$name" update; rc=$?
  (( rc == 0 || rc == 8 )) || rc=6
  trap - EXIT TERM INT
  DXB_UPDATE_APP_UNITS=''
  if (( ${#units[@]} )); then
    echo "starting $label again"
    # nothing replaced stays 6 (the output names the program that is down); a replaced one is 8
    _dxb_update_sessions_start "$name" "$label" "${units[@]}" || { (( rc == 6 )) || rc=8; }
  fi
  return $rc
}

# ---- the update job ------------------------------------------------------------------------
: "${DXB_UPDATE_JOB_FILE:=$DXB_RUN_DIR/update-job.json}"
: "${DXB_UPDATE_RESULT:=$DXB_RUN_DIR/update-result.json}"

dxb_update_job_unit() { [[ -f $DXB_UPDATE_JOB_FILE ]] && jq -r '.unit // empty' "$DXB_UPDATE_JOB_FILE" 2> /dev/null; return 0; }
dxb_update_job_running() { local u; u=$(dxb_update_job_unit); [[ -n $u ]] && systemctl is-active --quiet "$u"; }

# ---- starting a job (dxberry-update, and dxberry-app's install and remove: ruling 12) --------
# A job is "dxberry-update apply KIND [NAME]" in a transient unit. Expects settings.sh (the
# settings job, the pending network change and DXB_SYSTEMD_RUN).
: "${DXB_UPDATE_CMD:=/opt/dxberry/bin/dxberry-update}"
: "${DXB_UPDATE_LOCK_WAIT:=30}"
: "${DXB_CONFIG_LOCK_WAIT:=30}"

# dxb_update_lock: the update lock (update.lock, fd 6), held until the command exits: one update,
# install or removal is started at a time. 0 locked, 5 busy or lock unavailable.
dxb_update_lock() {
  local f=$DXB_RUN_DIR/update.lock
  mkdir -p "$DXB_RUN_DIR" 2> /dev/null || { echo "could not create the update lock directory" >&2; return 5; }
  command -v flock > /dev/null 2>&1 || { echo "flock is not installed; cannot lock updates" >&2; return 5; }
  exec 6> "$f" || { echo "could not open the update lock" >&2; return 5; }
  flock -w "$DXB_UPDATE_LOCK_WAIT" 6 || { echo "another update command is running; try again" >&2; exec 6>&-; return 5; }
}

# dxb_update_lock_settings: dxberry-config's own lock (its lock_config: the same file, fd 7), taken
# after the update lock, so an update never starts while a settings change is being started, kept
# or undone. dxberry-config never takes the update lock, so the two commands can never wait on
# each other; and it holds its lock only while it starts a job or keeps / undoes a network change,
# never for a whole settings job. 0 locked, 5 busy or lock unavailable.
dxb_update_lock_settings() {
  local f=$DXB_RUN_DIR/config.lock
  mkdir -p "$DXB_RUN_DIR" 2> /dev/null || { echo "could not create the settings lock directory" >&2; return 5; }
  command -v flock > /dev/null 2>&1 || { echo "flock is not installed; cannot lock settings" >&2; return 5; }
  exec 7> "$f" || { echo "could not open the settings lock" >&2; return 5; }
  flock -w "$DXB_CONFIG_LOCK_WAIT" 7 || { echo "a settings change is in progress; try again once it has started" >&2; exec 7>&-; return 5; }
}

# dxb_update_job_start KIND [NAME]: start the job "dxberry-update apply KIND [NAME]" and record it
# in a version-2 job file (request ID, unit, kind, name and started); the unit's name is left in
# DXB_UPDATE_JOB_UNIT. The caller holds dxb_update_lock; this takes the settings lock and refuses
# while an update or settings job runs or a network change waits to be kept or undone. A dxberry
# or rollback job runs from a copy of the command, because it replaces $DXB_OPT. 0 started, 5
# busy, 6 not started.
DXB_UPDATE_JOB_UNIT=''

_dxb_update_new_run_id() { od -An -N16 -tx1 /dev/urandom | tr -d ' \n'; }

# Atomic process-visible publication with exact readback; no caller may infer
# success from a partially written record. These documents grant no authority.
_dxb_update_write_record() {
  local file=$1 value=$2
  mkdir -p "${file%/*}" || return 6
  dxb_write_if_changed "$file" "$value" 600 || true
  [[ -f $file && ! -L $file && $(< "$file") == "$value" ]] || return 6
}

# A completion result must belong to the captured request and the execution
# gate must be free. Missing/legacy/corrupt evidence produces no completion.
_dxb_update_result_for_job() (
  local job=$1 id unit fd lock=$DXB_RUN_DIR/update-apply.lock result
  id=$(jq -er 'select(.version == 2) | .run_id | select(type == "string" and test("^[0-9a-f]{32}$"))' <<< "$job" 2>/dev/null) || { echo null; return; }
  unit=$(jq -r .unit <<< "$job")
  [[ $id != 00000000000000000000000000000000 && $unit == *-"$id" ]] || { echo null; return; }
  [[ -f $lock && ! -L $lock && $(stat -c '%u:%h:%s:%a' "$lock" 2>/dev/null) == 0:1:0:600 ]] || { echo null; return; }
  if ! exec {fd}< "$lock"; then echo null; return; fi
  if ! flock -s -n "$fd" 2>/dev/null; then echo null; return; fi
  [[ $lock -ef /proc/self/fd/$fd && ! -L $lock && $(stat -Lc '%u:%h:%s:%a' "/proc/self/fd/$fd" 2>/dev/null) == 0:1:0:600 ]] || { echo null; return; }
  result=$(jq -c --arg id "$id" --arg unit "$unit" '
    if type == "object" and .version == 2 and .run_id == $id and .unit == $unit
      and (.exit | type == "number" and . == floor and . >= 0 and . <= 255)
      and (.finished | type == "number" and . == floor and . >= 0)
    then . else null end' "$DXB_UPDATE_RESULT" 2>/dev/null) || result=null
  printf '%s\n' "${result:-null}"
)

dxb_update_job_start() {
  local kind=$1 name=${2:-} unit run_id previous_id record
  local -a cmd=("$DXB_UPDATE_CMD" apply "$kind")
  [[ -z $name ]] || cmd+=("$name")
  DXB_UPDATE_JOB_UNIT=''
  dxb_update_lock_settings || return 5
  if dxb_update_job_running; then echo "an update is still running; wait for it to finish (sudo dxberry-update job)" >&2; return 5; fi
  if dxb_settings_job_running; then echo "a settings change is still being applied; wait for it to finish (sudo dxberry-config job)" >&2; return 5; fi
  if dxb_netsafe_pending; then echo "the last network change waits to be kept or undone first (sudo dxberry-config confirm, or revert)" >&2; return 5; fi
  previous_id=$(jq -r '.run_id // empty' "$DXB_UPDATE_JOB_FILE" 2>/dev/null) || previous_id=''
  if ! run_id=$(_dxb_update_new_run_id) || [[ ! $run_id =~ ^[0-9a-f]{32}$ || $run_id == 00000000000000000000000000000000 || $run_id == "$previous_id" ]]; then
    echo 'could not identify the update request; nothing started' >&2
    return 6
  fi
  # a copy left by an earlier job is dropped whatever this job's kind (no job is running now)
  rm -rf "$DXB_UPDATE_WORK/run"
  if [[ $kind == dxberry || $kind == rollback ]]; then
    if ! { ( umask 077; mkdir -p "$DXB_UPDATE_WORK/run" ) && cp -r "$DXB_OPT/bin" "$DXB_OPT/lib" "$DXB_UPDATE_WORK/run/"; }; then
      echo "could not copy the update command to $DXB_UPDATE_WORK/run" >&2; return 6
    fi
    cmd=(env "DXB_LIB=$DXB_UPDATE_WORK/run/lib" "$DXB_UPDATE_WORK/run/bin/dxberry-update" apply "$kind")
  fi
  unit="dxberry-job-update-$kind${name:+-$name}-$run_id"
  record=$(jq -cn --arg u "$unit" --arg id "$run_id" --arg k "$kind" --arg n "$name" --argjson t "$(date +%s)" \
    '{version:2,run_id:$id,unit:$u,kind:$k,name:(if $n == "" then null else $n end),started:$t}') || return 6
  _dxb_update_write_record "$DXB_UPDATE_JOB_FILE" "$record" || { echo 'could not publish the update request; nothing started' >&2; return 6; }
  # the last job's result is moved aside, not deleted: the new job must never be shown with the old
  # exit, but a start that fails puts it back (the page still shows what happened last)
  rm -f "$DXB_UPDATE_RESULT.last"
  if [[ -e $DXB_UPDATE_RESULT ]]; then mv -f "$DXB_UPDATE_RESULT" "$DXB_UPDATE_RESULT.last"; fi
  if ! "$DXB_SYSTEMD_RUN" --quiet --collect --setenv="DXB_UPDATE_RUN_ID=$run_id" --setenv="DXB_UPDATE_RUN_UNIT=$unit" \
    --unit="$unit" --description="DXBerry update ($kind${name:+ $name})" "${cmd[@]}" > /dev/null 2>&1; then
    if [[ -e $DXB_UPDATE_RESULT.last ]]; then mv -f "$DXB_UPDATE_RESULT.last" "$DXB_UPDATE_RESULT"; fi
    echo "could not start the update job" >&2; return 6
  fi
  rm -f "$DXB_UPDATE_RESULT.last"
  # shellcheck disable=SC2034  # read by the commands that start jobs (dxberry-update, dxberry-app)
  DXB_UPDATE_JOB_UNIT=$unit
}
