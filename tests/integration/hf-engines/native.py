"""Exercise the installed modem engines and full local operating window in isolation."""
import faulthandler
faulthandler.enable()
faulthandler.dump_traceback_later(65,repeat=True)
print("Starting isolated ARM64 operating test.",flush=True)
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import tkinter as tk

from hfmodem.core import config
from hfmodem_desk import Desk, MODES, setup_radio

assert {v for _,v in socket.if_nameindex()}=={"lo"}
radio={"radio":"fixture","label":"Isolated receiver","call":"K2ABC","grid":"FN31","ptt":"cat","rigctld":"127.0.0.1:4592"}
settings={"center":"10135000","bandwidth":"500","licence":"general","power":"10"}
with tempfile.TemporaryDirectory() as td:
    root=Path(td)
    view=root/"radio.json"
    view.write_text(json.dumps(radio))
    window=tk.Tk();desk=Desk(window,view);window.update()
    assert not desk.child and not desk.armed
    assert desk.actions["stop"].instate(["disabled"]) and not desk.packet_form.winfo_ismapped()
    desk.fields["mode"].set("Brubru · Robust Packet")
    window.update()
    assert desk.packet_form.winfo_ismapped() and desk.send_button.instate(["disabled"])
    assert desk.actions["exchange"]["text"]=="Enable packet sending"
    window.destroy()
    for mode in MODES.values():
        print("Testing modem",mode,flush=True)
        cfg=root/(mode+".toml")
        cfg.write_text(setup_radio(radio,dict(settings,mode=mode),False))
        loaded=config.load(cfg,environ={"HFMODEM_RIG":"generic"})
        assert not loaded.station.transmit and loaded.selected_rig=="generic" and loaded.rig.port==4592
        assert not loaded.protocols[mode].listen
        subprocess.run([sys.executable,"/src/provision/lib/hfmodem_desk.py","bench",mode,"K2ABC","W1XYZ"],
                       cwd=root,check=True,timeout=100)
    assert (Path("/usr/lib/dxberry-hfmodem/pat")).is_file()
    subprocess.run(["/usr/lib/dxberry-hfmodem/pat","version"],check=True,timeout=10)
    try:
        setup_radio(dict(radio,ptt="none"),dict(settings,mode="pactor"),True)
    except ValueError:pass
    else:raise AssertionError("Unassigned PTT was accepted")
    print("Four engines, offline mail and packet rehearsals, radio-independent settings, native GUI and private Pat host passed.")
