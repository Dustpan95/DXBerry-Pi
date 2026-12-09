#!/bin/bash
# Exercise a previous public updater against the candidate package, offline.
# Run in a disposable native-architecture root with no station hardware.
set -euo pipefail
packages=$(realpath "${1:?directory of update archives and checksum files}")
previous=${2:?previous version}
candidate=${3:?candidate version}
export DXB_ROOT=$PWD DXB_LIB=$PWD/provision/lib DXB_TEMPLATES=$PWD/provision/templates
export DXB_PROGRAM_STATE_CMD=$PWD/tests/fixtures/program-state.sh
TEST_TMP=$(mktemp -d)
export TEST_TMP
trap 'rm -rf -- "$TEST_TMP"' EXIT
source tests/lib.sh
source tests/test_update.sh
up_env
up_provision_stub

for version in "$previous" "$candidate"; do
  (cd "$packages" && sha256sum -c "dxberry-pi-$version.tar.gz.sha256")
done
mkdir -p "$DXB_OPT"
tar -xzf "$packages/dxberry-pi-$previous.tar.gz" --strip-components=1 -C "$DXB_OPT"
[[ $(cat "$DXB_OPT/VERSION") == "$previous" ]]
name=dxberry-pi-$candidate.tar.gz
cp "$packages/$name" "$packages/$name.sha256" "$TEST_TMP/http/"
jq -n --arg v "$candidate" --arg n "$name" '[{tag_name:("v"+$v),prerelease:false,draft:false,
  assets:([$n,$n+".sha256"]|map({name:.,browser_download_url:("http://files/"+.)}))}]' > "$TEST_TMP/http/releases.json"

export DXB_APPS_HOME=$TEST_TMP/operator DXB_RADIOS_FILE=$DXB_STATE_DIR/radios.json
export HOME=$DXB_APPS_HOME PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$DXB_OPT/lib
box=$HOME/.local/share/pat/mailbox/W1XYZ
mkdir -p "$box/in" "$box/.dxberry-drafts" "$HOME/.config/pat" "$HOME/.fldigi-bench/images"
printf '%s\n' '{"version":1,"radios":{"bench":{"owner":"mercurygw"}}}' > "$DXB_RADIOS_FILE"
printf '%s\n' '{"mycall":"W1XYZ","locator":"FN31","connect_aliases":{}}' > "$HOME/.config/pat/config.json"
printf 'Mid: PREVIOUS\r\nFrom: K2ABC\r\nSubject: Previous mail\r\nBody: 5\r\n\r\nhello\r\n' > "$box/in/PREVIOUS.b2f"
printf '%s\n' '{"revision":"prior","to":"K2ABC","subject":"Existing draft","body":"still here"}' > "$box/.dxberry-drafts/draft.json"
cp tests/fixtures/apps/fldigi_def.xml "$HOME/.fldigi-bench/fldigi_def.xml"
printf 'saved chart\n' > "$HOME/.fldigi-bench/images/previous.png"
python3 - <<'SEED'
from mercury_gateway import DEFAULT, Station
s = Station("bench")
s.save(dict(DEFAULT, callsign="W1XYZ", grid="FN31", frequency=10135000, answer=True), False, True)
with s.database() as db:
    db.execute("INSERT INTO posts(ts,call,body) VALUES(?,?,?)",(1,"K2ABC","Original post"))
    db.execute("INSERT INTO heard VALUES(?,?,?,?,?,?)",("K2ABC",10135000,"",500,-8.5,1))
SEED
sha256sum "$DXB_BOOT_DIR/dxberry.txt" "$DXB_RADIOS_FILE" "$HOME/.config/pat/config.json" \
  "$HOME/.local/share/dxberry-gateway/bench/profile.json" "$box/in/PREVIOUS.b2f" "$box/.dxberry-drafts/draft.json" \
  "$HOME/.fldigi-bench/fldigi_def.xml" "$HOME/.fldigi-bench/images/previous.png" > "$TEST_TMP/preserved"

# shellcheck source=provision/lib/update.sh
source "$DXB_OPT/lib/update.sh"
dxb_update_apply_dxberry || exit 1
[[ $(cat "$DXB_OPT/VERSION") == "$candidate" && $(cat "$DXB_OPT.prev/VERSION") == "$previous" ]]
sha256sum -c "$TEST_TMP/preserved"
python3 - <<'VERIFY'
import ctypes
from mercury_gateway import Station
from mercury_gateway_files import ASSET
from winlink_mail import dispatch
v = Station("bench").report()
assert v["posts"][0]["body"] == "Original post" and v["heard"][0]["snr"] == -8.5
assert v["profile"]["frequency"] == 10135000 and v["profile"]["answer"] and not v["profile"]["scan"]
assert dispatch("read","",{"folder":"in","mid":"PREVIOUS"})["body"] == "hello"
assert dispatch("draft","",{})["body"] == "still here"
assert dispatch("account","",{})["call"] == "W1XYZ"
ctypes.CDLL(str(ASSET))
VERIFY
echo "Released updater $previous preserved station data and installed $candidate."
