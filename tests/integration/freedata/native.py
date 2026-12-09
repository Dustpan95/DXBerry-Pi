"""Open the actual packaged FreeDATA GUI and API in a private ARM64 station."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request

from freedata_station import configure, read, PORT
from freedata_server.audio import fetch_audio_devices

with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    os.environ.update(HOME=td,XDG_RUNTIME_DIR=td,FREEDATA_CONFIG=str(root/"radio.ini"),FREEDATA_DATABASE=str(root/"mail.db"))
    subprocess.run(["pulseaudio","--start","--exit-idle-time=-1"],check=True)
    for name in ("transmit","receive"):
        subprocess.run(["pactl","load-module","module-null-sink","sink_name="+name],check=True)
    os.environ.update(PULSE_SOURCE="receive.monitor",PULSE_SINK="transmit")
    cfg = root/"radio.ini"
    configure(cfg,"N0CALL","FN31","127.0.0.1:4534","vox")
    pref=read(cfg)
    assert not pref.getboolean("STATION","respond_to_cq") and not pref.getboolean("MESSAGES","enable_auto_repeat")
    assert pref.getboolean("EXP","enable_groupchat")
    inputs,outputs=fetch_audio_devices([],[])
    for key,devices in (("input_device",inputs),("output_device",outputs)):
        pref["AUDIO"][key]=next(x["id"] for x in devices if x["name"]=="pulse")
    with cfg.open("w") as fp:
        pref.write(fp)
    server=subprocess.Popen([sys.executable,"-m","freedata_server.server"],cwd=root)
    def get(path):
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}"+path,timeout=2) as response:
            return response.read()
    try:
        for _ in range(100):
            assert server.poll() is None, "FreeDATA stopped at startup"
            try:
                page=get("/gui/")
                break
            except OSError:
                time.sleep(.3)
        else:
            raise RuntimeError("GUI did not start")
        assert b"<script" in page and len(page)>500
        version=json.loads(get("/version"))
        assert version
        print("Opened native FreeDATA GUI and version API",version,flush=True)
    finally:
        server.terminate()
        try:
            server.wait(5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
