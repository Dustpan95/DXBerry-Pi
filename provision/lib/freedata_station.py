"""Configure and supervise native FreeDATA's private server and operator desktop."""
from configparser import ConfigParser
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

PROGRAM = Path("/usr/lib/dxberry-freedata")
PORT = 8550


def read(path):
    cfg = ConfigParser(interpolation=None)
    with path.open() as source:
        cfg.read_file(source)
    return cfg


def store(cfg,path):
    path.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
    with tempfile.NamedTemporaryFile("w",dir=path.parent,delete=False) as output:
        tmp = Path(output.name)
        try:
            cfg.write(output)
            output.flush()
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)


def configure(path, call, grid, rig, ptt, template=None):
    cfg = read(path if path.is_file() else template or PROGRAM/"freedata_server/config.ini.example")
    if not re.fullmatch(r"[A-Z0-9]{3,9}",call) or not re.fullmatch(r"[A-Ra-r]{2}[0-9]{2}(?:[A-Xa-x]{2})?",grid):
        raise ValueError("Set the station callsign and grid locator first.")
    host, port = rig.rsplit(":",1)
    if host != "127.0.0.1" or not 1<=int(port)<=65535 or ptt not in ("cat","vox"):
        raise ValueError("Configure this radio's CAT or VOX keying and audio before starting FreeDATA.")
    if not path.exists():
        for section, pairs in {"STATION":{"respond_to_cq":"False","enable_explorer":"False","enable_stats":"False"},
                "MESSAGES":{"enable_auto_repeat":"False"},"EXP":{"enable_groupchat":"True"}}.items():
            cfg[section].update(pairs)
    cfg["NETWORK"].update({"modemaddress":"127.0.0.1","modemport":str(PORT)})
    cfg["STATION"].update({"mycall":call,"mygrid":grid})
    cfg["RIGCTLD"].update(ip=host,port=port,path="",command="",arguments="")
    cfg["RADIO"].update(control="rigctld" if ptt=="cat" else "disabled",serial_port="",ptt_port="ignore")
    cfg["GUI"]["auto_run_browser"]="False"
    cfg["SOCKET_INTERFACE"]["enable"]="False"
    store(cfg,path)


def station_audio(path):
    # PortAudio caches the ALSA inventory at import time. An explicit named PCM
    # also works on a bench without physical cards and cannot select the APRS card.
    config=path.parent/"station-asound.conf"
    config.write_text("""</usr/share/alsa/alsa.conf>
pcm.dxberry_station {
  type pulse
  hint { show on description "DXBerry station audio" }
}
""")
    os.environ["ALSA_CONFIG_PATH"]=str(config)
    from freedata_server.audio import fetch_audio_devices
    inputs,outputs=fetch_audio_devices([],[])
    cfg=read(path)
    for key, devices in (("input_device",inputs),("output_device",outputs)):
        endpoint=next((item for item in devices if item["name"]=="dxberry_station"),None)
        if not endpoint:
            raise ValueError(f"Assigned PCM unavailable for {key}. PortAudio devices: {[d['name'] for d in devices]}")
        cfg["AUDIO"][key]=endpoint["id"]
    store(cfg,path)


def run(path):
    sys.path.insert(0,str(PROGRAM))
    station_audio(path)
    env=dict(os.environ,PYTHONPATH=str(PROGRAM),FREEDATA_CONFIG=str(path),FREEDATA_DATABASE=str(path.parent/"messages.db"),
             XDG_CONFIG_HOME=str(path.parent/"xdg"))
    workers=[]
    def stop(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM,stop)
    try:
        workers.append(subprocess.Popen([sys.executable,"-m","freedata_server.server"],cwd=path.parent,env=env))
        url=f"http://127.0.0.1:{PORT}/gui/"
        for _ in range(120):
            if workers[0].poll() is not None:
                raise ValueError("FreeDATA stopped during startup. Check the radio session journal.")
            try:
                with urllib.request.urlopen(url,timeout=1) as resp:
                    if resp.status==200:
                        break
            except OSError:
                time.sleep(.25)
        else:
            raise ValueError("FreeDATA did not open its local GUI.")
        workers.append(subprocess.Popen(["chromium","--no-first-run","--disable-background-networking",
                     "--user-data-dir="+str(path.parent/"browser"),"--app="+url],env=env))
        while all(p.poll() is None for p in workers):
            time.sleep(.3)
        if workers[0].poll() not in (None,0):
            raise ValueError("FreeDATA exited unexpectedly.")
    finally:
        for proc in reversed(workers):
            proc.terminate()
        for proc in reversed(workers):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__=="__main__":
    try:
        if sys.argv[1]=="configure":
            configure(Path(sys.argv[2]),*sys.argv[3:])
        elif sys.argv[1]=="run":
            run(Path(sys.argv[2]))
        else:
            raise ValueError("Unknown FreeDATA operation.")
    except (OSError,ValueError,KeyError) as e:
        sys.exit(str(e))
