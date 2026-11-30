#!/usr/bin/env bash
# A new desktop only supplies a module and its normal session environment.
test_native_vnc_radio_inheritance() {
  assert_ok python3 - "$DXB_LIB/native-vnc.py" "$TEST_TMP" <<'PY'
import importlib.util
import json
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("viewer", sys.argv[1])
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
root = Path(sys.argv[2])
v.CONFIG, v.APPS, v.RUN = root/"config", root/"apps", root/"run"
v.APPS.mkdir()
(v.CONFIG/"radios").mkdir(parents=True)
(v.CONFIG/"excluded").mkdir()
settings = dict(interface="eth0", network="192.168.7.0/24", login="operator", port=5910)
v.radio_file("hf").write_text(json.dumps(settings))
(v.APPS/"first.sh").touch()
(v.APPS/"off.sh").touch()
v.excluded("off-hf").touch()
(v.APPS/"custom.sh").touch()
(v.CONFIG/"custom-hf.json").write_text(json.dumps(dict(settings, port=5950)))
before = root/"boot"
v.generate(before)
(v.APPS/"another.sh").touch()
after = root/"reload"
v.generate(after)
def wanted(output, session):
    return (output/f"dxberry-screen@{session}.service.wants"/f"dxberry-native-vnc@{session}.service").is_symlink()
assert wanted(before, "first-hf") and not wanted(before, "another-hf")
assert wanted(after, "another-hf") and not wanted(after, "another-vhf")
assert not wanted(after, "off-hf") and not wanted(after, "custom-hf")
dropin = (after/"dxberry-native-vnc@another-hf.service.d/20-radio.conf").read_text()
assert "IPAddressDeny=any" in dropin and "IPAddressAllow=192.168.7.0/24" in dropin
assert "ExecCondition=/opt/dxberry/bin/dxberry-vnc desktop %i" in dropin
(v.RUN/"sessions").mkdir(parents=True)
(v.RUN/"sessions/another-hf.env").write_text("SCREEN=no\n")
assert v.desktop("another-hf")["SCREEN"] == "no"
os.environ["DXB_VNC_INHERITED_NETWORK"] = settings["network"]
assert v.viewer_settings("another-hf","104") == settings
assert v.viewer_settings("another-hf","105")["port"] == 5911
assert v.viewer_settings("custom-hf","104")["port"] == 5950
for session, network in [("off-hf",settings["network"]), ("another-hf","192.168.9.0/24")]:
    os.environ["DXB_VNC_INHERITED_NETWORK"] = network
    try:
        v.viewer_settings(session, "104")
    except ValueError:
        pass
    else:
        raise AssertionError("unexpected access for " + session)
v.radio_file("hf").unlink()
v.generate(root/"disabled")
assert not wanted(root/"disabled","another-hf")
PY
}
