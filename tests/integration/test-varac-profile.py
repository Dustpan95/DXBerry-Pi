"""Exercise the production VarAC launcher with a local command port and no radio."""
import configparser
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAUNCH = ROOT / "provision/bin/dxberry-varac"


def executable(path, source):
    path.write_text(source)
    path.chmod(0o755)


with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp)
    kit = home / "apps"
    (kit / "varac").mkdir(parents=True)
    (kit / "xara").mkdir()
    for filename in ("License.txt", "THIRD-PARTY-LICENSES.txt", "README.txt",
                     "VarAC_cat_commands.ini", "VarAC_UI_languages.ini", "VarAC_templates.ini"):
        (kit / "varac" / filename).touch()
    executable(kit / "xara/xara", """#!/usr/bin/python3
import json, os, socket, sys
from pathlib import Path
with socket.socket() as s:
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 8300))
    s.listen()
    Path("args.json").write_text(json.dumps(sys.argv[1:]))
    while True:
        conn, _ = s.accept()
        conn.close()
""")
    executable(kit / "varac/VarAC", "#!/bin/sh\nexit 0\n")
    env = dict(os.environ, HOME=tmp, DXB_APPS_OPT=str(kit), DXB_LIB=str(ROOT / "provision/lib"))
    def run(radio, mode, call, port):
        subprocess.run([LAUNCH, radio, mode, call, "CN87AA", f"127.0.0.1:{port}"],
                       env=dict(env, CARD=radio.upper(), RIGCTLD=f"127.0.0.1:{port}"),
                       check=True, timeout=12)
        folder = home / "varac" / radio
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read(folder / "VarAC.ini")
        args = json.loads((folder / "args.json").read_text())
        assert cfg["VARAHF_CONFIG"]["VarahfLaunchOnModemConnect"] == "OFF"
        assert cfg["MY_INFO"]["Mycall"] == call and args[args.index("--call")+1] == call
        assert cfg["MY_INFO"]["MyLocator"] == "CN87AA"
        assert cfg["RIG_HAMLIB_CONFIG"]["HamlibRigctldPort"] == str(port)
        return cfg, args
    cfg, args = run("portable", "cat", "K7ABC", 4542)
    assert cfg["QSO"]["DisablePTT"] == "OFF"
    assert [args[args.index(k)+1] for k in ("--capture","--playback","--ptt")] == [
        "PORTABLE.in", "PORTABLE", "rigctld:127.0.0.1:4542"]
    ini = home / "varac/portable/VarAC.ini"
    ini.write_bytes(ini.read_bytes().replace(b"DisablePTT=OFF",b"DisablePTT=ON") + b"[PERSONAL]\r\nKeep=100%\r\n")
    cfg, _ = run("portable", "cat", "K7ABC", 4542)
    assert cfg["QSO"]["DisablePTT"] == "ON" and cfg["PERSONAL"]["Keep"] == "100%"
    cfg, args = run("base", "receive", "N1ABC", 4536)
    assert cfg["QSO"]["DisablePTT"] == "ON" and "--radio" not in args and "null" in args
    cfg, args = run("base", "vox", "N1ABC", 4536)
    assert cfg["QSO"]["DisablePTT"] == "OFF" and args[args.index("--ptt")+1] == "vox"
    subprocess.run([LAUNCH, "custom", "manual"], env=env, check=True)
    assert not (home / "varac/custom/VarAC.ini").exists()
