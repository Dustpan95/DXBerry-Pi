"""Cross two native Dire Wolf audio devices and deliver a binary file between Pat mailboxes."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
import subprocess as sp
import sys
import tempfile
import time

from winlink_transport import prepare


def port_ready(port, proc):
    for _ in range(120):
        if proc.poll() is not None:
            raise RuntimeError(f"{proc.args[0]} stopped early")
        try:
            with socket.create_connection(("127.0.0.1", port), .3):
                return
        except OSError:
            time.sleep(.1)
    raise RuntimeError(f"Port {port} did not open")


def trial(mode, root):
    transport = "varahf" if mode=="xara" else "ax25"
    root.mkdir()
    calls = ["W1XYZ", "K2ABC"]
    environments, boxes = [], []
    with ExitStack() as stack:
        def spawn(args, env):
            proc = sp.Popen(args, env=env)
            def close():
                proc.terminate()
                try:
                    proc.wait(3)
                except sp.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            stack.callback(close)
            return proc
        if mode == "xara":
            # Drive both isolated monitor clocks before XARA starts its capture watchdog.
            silence = stack.enter_context(open("/dev/zero","rb"))
            for i in range(2):
                player=sp.Popen(["pacat","--playback","--device=station"+str(i),"--rate=48000",
                                 "--channels=1","--format=s16le","--latency-msec=10"],stdin=silence)
                stack.callback(player.wait,3)
                stack.callback(player.terminate)
            time.sleep(.5)
        for i, call in enumerate(calls):
            home = root / str(i)
            home.mkdir()
            env = dict(os.environ, HOME=str(home), PULSE_SOURCE="station"+str(1-i)+".monitor", PULSE_SINK="station"+str(i))
            environments.append(env)
            cfg = dict(mycall=call, locator="FN31", version_reporting_disabled=True, auto_download_size_limit=65536)
            # An existing message provides the normal offline account confirmation used by Pat.
            box = home/".local/share/pat/mailbox"/call
            (box/"archive").mkdir(parents=True)
            (box/"archive/EXISTING.b2f").write_bytes(b"Mid: EXISTING\r\nFrom: K2ABC\r\nTo: W1XYZ\r\nSubject: Earlier\r\nBody: 4\r\n\r\ntest\r\n")
            boxes.append(box)
            folder = home/"profiles"
            prepare({"mode":mode,"bandwidth":500}, cfg, folder, home,
                    {"device":"pulse","rigctld":"","ptt":"vox","index":i})
            config = json.loads((folder/(mode+".json")).read_text())
            if mode == "xara":
                port = int(config["varahf"]["addr"].split(":")[1])
                args = ["/opt/xara", *json.loads((home/"xara.json").read_text())]
                # No ALSA hardware in this namespace. Name each side of the virtual cable explicitly.
                args[args.index("--audio")+1] = "pulse"
                args[args.index("--capture")+1] = env["PULSE_SOURCE"]
                args[args.index("--playback")+1] = env["PULSE_SINK"]
            else:
                port = 8312+i
                config["agwpe"]["addr"] = "127.0.0.1:"+str(port)
                path = home/"direwolf.conf"
                path.write_text(path.read_text().replace("AGWPORT 8312", "AGWPORT "+str(port)))
                args = ["direwolf","-t","0","-c",str(path)]
            dest = home/".config/pat/config.json"
            dest.parent.mkdir(parents=True)
            dest.write_text(json.dumps(config))
            modem = spawn(args, env)
            port_ready(port, modem)
        peer = spawn(["pat","--listen",transport,"http","--addr","127.0.0.1:18500"], environments[1])
        port_ready(18500, peer)
        time.sleep(2)
        payload = bytes(range(256))
        file = root/"sample.bin"
        file.write_bytes(payload)
        sp.run(["pat","compose","--attachment",str(file),"--p2p-only","--subject","Packet delivery","--",calls[1]],
               input=b"Packet mail bench\n", env=environments[0], check=True, timeout=15)
        msg, = (boxes[0]/"out").glob("*.b2f")
        sp.run(["pat","connect",transport+":///"+calls[1]+"?p2p=true"], env=environments[0], check=True, timeout=170)
        assert payload in (boxes[1]/"in"/msg.name).read_bytes()
        assert (boxes[0]/"sent"/msg.name).exists() and not msg.exists()
        print(f"{mode}: native Pat received matching binary attachment", flush=True)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    os.environ["XDG_RUNTIME_DIR"] = tmp
    sp.run(["pulseaudio","--start","--exit-idle-time=-1"], check=True)
    for i in range(2):
        sp.run(["pactl","load-module","module-null-sink","sink_name=station"+str(i)], check=True)
    for mode in sys.argv[1:] or ("packet1200", "packet300"):
        trial(mode, root/mode)
