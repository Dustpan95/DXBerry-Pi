"""Operate one relay client and its modem within the radio's existing screen session."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from tkinter import messagebox, ttk

LABELS = {"js8mail":"JS8Mail","hrrm":"Ham Radio Relay Messenger","ardopmesh":"ARDOP Mesh Chat"}
CALL = re.compile(r"[A-Z0-9]{2,9}(?:-[0-9]{1,2})?")
ROOT = Path(os.environ.get("DXB_APPS_OPT","/opt/dxberry-apps"))
LIB = Path(__file__).resolve().parent


def atomic(path, text):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        name=Path(f.name)
        try:
            f.write(text.encode()); f.flush()
            os.replace(name,path)
        finally:
            name.unlink(missing_ok=True)


def ini_values(path, values):
    text=path.read_text() if path.exists() else ""
    match=re.search(r"(?ms)^\[Configuration\]\s*\n(.*?)(?=^\[|\Z)",text)
    if not match:
        raise ValueError("The JS8Call radio profile has not been prepared.")
    section=match[1]
    for key,value in values.items():
        pattern=re.compile(r"(?m)^"+re.escape(key)+r"=[^\n]*$")
        line=key+"="+value
        if pattern.search(section): section=pattern.sub(lambda _:line,section,1)
        else: section=section.rstrip()+"\n"+line+"\n"
    atomic(path,text[:match.start(1)]+section+text[match.end(1):])


def mesh_profile(station, peer, port, active, folder):
    if not CALL.fullmatch(peer):
        raise ValueError("Enter the callsign and SSID used by your mesh partner.")
    if peer == station:
        raise ValueError("Enter the other station’s callsign.")
    return {"mesh":{"callsign":station,"mesh_dest_callsign":"QMESH-0"},
            "ardop":{"enabled":True,"host":"127.0.0.1","port":port},
            "security":{"enable_encryption":False,"key_hex":None},
            "tcp_mesh":{"server":{"enabled":False},"links":[]},
            "routing":{"ogm_interval_seconds":600,"route_expiry_seconds":1200,"neighbor_expiry_seconds":610},
            "chat":{"node_mode":"full" if active else "monitor","sync":{"enabled":False,"auto_sync_on_new_peer":False},
                    "db_path":str(folder/"chat.sqlite"),"peers":{peer:{"nick":peer,"node_id_hex":peer.encode().ljust(8,b"\0")[:8].hex()}}}}


class Session:
    def __init__(self,name,profile):
        self.name=name
        self.profile=Path(profile)
        self.radio=json.loads(self.profile.read_text())
        self.folder=self.profile.parent
        self.children=[]
        self.log=None
        self.null_sink=None
        self.env=dict(os.environ)

    def launch(self,argv,env=None,cwd=None):
        proc=subprocess.Popen(argv,env=env or self.env,cwd=cwd or self.folder,stdin=subprocess.DEVNULL,
                              stdout=self.log,stderr=subprocess.STDOUT)
        self.children.append(proc)
        return proc

    def wait_port(self,port):
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            if any(p.poll() is not None for p in self.children):
                break
            try:
                with socket.create_connection(("127.0.0.1",port),timeout=.2): return
            except OSError: time.sleep(.15)
        raise RuntimeError(f"The local service on port {port} did not start. Open the session log.")

    def start(self,active,peer):
        r=self.radio; index=r["index"]
        if not CALL.fullmatch(r["call"]):
            raise ValueError("Set the station callsign first.")
        if active and r["ptt"] not in ("cat","vox"):
            raise ValueError("Configure CAT or VOX PTT before enabling the radio transmitter.")
        path=self.folder/"session.log"
        if path.is_file() and path.stat().st_size>1048576: path.replace(path.with_suffix(".previous"))
        self.log=path.open("ab")
        if not active and self.name in ("js8mail","hrrm"):
            sink="relay_silent_"+r["radio"]
            loaded=subprocess.run(["pactl","load-module","module-null-sink","sink_name="+sink],
                                  capture_output=True,text=True,timeout=5,check=True)
            self.null_sink=int(loaded.stdout.strip())
            self.env["PULSE_SINK"]=sink
        if self.name=="js8mail": self.js8(active)
        elif self.name=="hrrm": self.hrrm(active)
        else: self.ardop(active,peer,index)

    def js8(self,active):
        r=self.radio
        rig="relay-"+r["radio"]
        cfg=Path.home()/".config"/("JS8Call - "+rig+".ini")
        session="active-" + rig if active else "observe-" + rig
        copy=cfg.with_name("JS8Call - "+session+".ini")
        if not copy.exists(): shutil.copyfile(cfg,copy)
        # Bring forward only station-owned wiring when a card, PTT or CAT profile changes.
        keys={"MyCall","MyGrid","SoundInName","SoundOutName","Rig","CATNetworkPort","PTTMethod","PTTport",
              "TCPEnabled","TCPServer","TCPServerPort","AcceptTCPRequests"}
        values=dict(line.split("=",1) for line in cfg.read_text().splitlines() if line.partition("=")[0] in keys)
        values.update(AutoreplyOnAtStartup="false",TransmitOFF="false" if active else "true",SpotToAPRS="false")
        if not active:
            values.update(Rig="None",SoundOutName=self.env["PULSE_SINK"])
        ini_values(copy,values)
        exe=next((x for x in (shutil.which("JS8Call"),ROOT/"js8call/squashfs-root/AppRun",shutil.which("js8call"))
                  if x and os.access(x,os.X_OK)),None)
        if not exe: raise ValueError("Install JS8Call from Programs.")
        self.launch([exe,"--rig-name="+session])
        port=18400+r["index"]
        self.wait_port(port)
        ui=19400+r["index"]
        self.launch([sys.executable,"-m","js8mail.tools.app","--host","127.0.0.1","--port",str(port),
                     "--ui-host","127.0.0.1","--ui-port",str(ui),"--tx-mode","automatic" if active else "observe",
                     "--route-hints-url","","--database",str(self.folder/"mail.sqlite")],
                    env=dict(self.env,PYTHONPATH=str(ROOT/"js8mail/src")))
        self.wait_port(ui)
        self.launch(["chromium","--app=http://127.0.0.1:"+str(ui),"--disable-background-networking",
                     "--disable-dev-shm-usage","--user-data-dir="+str(self.folder/"browser")])

    def hrrm(self,active):
        r=self.radio
        root=ROOT/"hrrm"
        userdir=Path.home()/(".HRRM_"+r["radio"])
        for name in ("received_images","received_files","hrrm_files"):
            (userdir/name).mkdir(parents=True,exist_ok=True)
        for template in root.glob("*.tpl"):
            if not (userdir/template.name).exists(): shutil.copyfile(template,userdir/template.name)
        state=userdir/"saamcom_save_data.txt"
        data=json.loads(state.read_text()) if state.exists() else {"params":{}}
        data["params"].update(CallSign=r["call"])
        atomic(state,json.dumps(data))
        cfg=Path.home()/(".fldigi-hrrm-"+r["radio"])
        if not active:
            # A separate receive profile disconnects all keying interfaces even if a desktop button is pressed.
            rx=self.folder/"fldigi-rx";rx.mkdir(exist_ok=True)
            raw=(cfg/"fldigi_def.xml").read_bytes()
            for key in (b"CHKUSEHAMLIBIS",b"CHKUSEXMLRPCIS",b"FLRIG_AUTO_ENABLE",b"RTSPTT",b"DTRPTT",b"HAMLIBCMDPTT",b"USETTYPTT"):
                raw=re.sub(b"<"+key+b">[^<]*</"+key+b">",b"<"+key+b">0</"+key+b">",raw)
            (rx/"fldigi_def.xml").write_bytes(raw);cfg=rx
        self.launch(["fldigi","--config-dir",str(cfg)+"/"])
        port=7362+r["index"]; self.wait_port(port)
        self.launch([root/"runtime/bin/python",root/"hrrm.py","--opmode=fldigi","--fldigi=127.0.0.1:"+str(port),
                     "--instance="+r["radio"],"--listenonly="+("false" if active else "true")],cwd=root)

    def ardop(self,active,peer,index):
        base=31000+index*3
        cfg=mesh_profile(self.radio["call"],peer,base+2,active,self.folder)
        atomic(self.folder/"config.yaml",json.dumps(cfg))  # JSON is valid YAML.
        atomic(self.folder/"peer",peer)
        self.launch([ROOT/"meshardop/ardopcf","-m",str(base),self.radio["device"],self.radio["device"] if active else "null"])
        self.wait_port(base)
        self.launch([sys.executable,LIB/"ardop_mesh_host.py",self.profile,"active" if active else "receive",str(base)])
        # Connecting to the bridge is the GUI's first action. Its native client retries on startup.
        self.launch([sys.executable,ROOT/"ardopmesh/GUI.py"])

    def stop(self):
        for child in reversed(self.children):
            if child.poll() is None:
                child.terminate()
                try: child.wait(4)
                except subprocess.TimeoutExpired: child.kill(); child.wait()
        self.children.clear()
        if self.null_sink is not None:
            subprocess.run(["pactl","unload-module",str(self.null_sink)],check=False,timeout=5)
            self.null_sink=None
        if self.log: self.log.close();self.log=None


def main():
    name,path=sys.argv[1:]; session=Session(name,path)
    root=tk.Tk();root.title(LABELS[name]); root.minsize(350,290)
    panel=ttk.Frame(root,padding=18);panel.pack(fill="both",expand=True)
    ttk.Label(panel,text=LABELS[name],font=("sans",18)).pack(anchor="w")
    ttk.Label(panel,text=session.radio["call"]+"  ·  "+session.radio["radio"]).pack(anchor="w",pady=(3,12))
    engines = {"js8mail":"JS8Call", "hrrm":"fldigi", "ardopmesh":"ARDOP"}
    ttk.Label(panel,text=f"Background modem: {engines[name]}").pack(anchor="w")
    peer=tk.StringVar()
    if name=="ardopmesh":
        stored=session.folder/"peer"
        if stored.exists(): peer.set(stored.read_text())
        ttk.Label(panel,text="Partner callsign including SSID").pack(anchor="w")
        ttk.Entry(panel,textvariable=peer).pack(fill="x")
    status=tk.StringVar(value="Open the receiver to listen, or enable transmit to exchange messages.")
    ttk.Label(panel,textvariable=status,wraplength=320).pack(anchor="w",pady=8)
    buttons=ttk.Frame(panel);buttons.pack(fill="x")
    def start(active):
        if active and not messagebox.askyesno(LABELS[name],"Allow this relay and its modem to transmit using the assigned radio?"): return
        try:
            for b in (listen,operate): b.state(["disabled"])
            status.set("Starting the modem and operating window…");root.update_idletasks()
            session.start(active,peer.get().strip().upper())
            stop_button.state(["!disabled"])
            status.set("Operating with RF enabled." if active else "Monitoring with transmitter disabled.")
        except (ValueError,RuntimeError,OSError,subprocess.SubprocessError) as exc:
            stop();status.set(str(exc))
    def stop():
        session.stop()
        stop_button.state(["disabled"])
        for b in (listen,operate):b.state(["!disabled"])
        status.set("Modem and client stopped.")
    listen=ttk.Button(buttons,text="Open receiver",command=lambda:start(False));listen.grid(row=0,column=0,sticky="ew",padx=2,pady=3)
    operate=ttk.Button(buttons,text="Open with transmit enabled",command=lambda:start(True));operate.grid(row=1,column=0,sticky="ew",padx=2,pady=3)
    stop_button=ttk.Button(buttons,text="Stop session",command=stop,state="disabled")
    stop_button.grid(row=1,column=1,sticky="ew",padx=2)
    buttons.columnconfigure(0,weight=1)
    def log():
        win=tk.Toplevel(root);win.title("Session log");text=tk.Text(win,wrap="word");text.pack(expand=True,fill="both")
        try:
            with (session.folder/"session.log").open("rb") as f:
                f.seek(max(0,os.fstat(f.fileno()).st_size-24000));text.insert("end",f.read().decode(errors="replace"))
        except FileNotFoundError:text.insert("end","No session has started.")
        text.configure(state="disabled");text.see("end")
    ttk.Button(panel,text="Session log",command=log).pack(anchor="w",pady=8)
    def poll():
        if any(c.poll() is not None for c in session.children):
            stop();status.set("The session ended. See the session log for modem and client messages.")
        root.after(1000,poll)
    root.after(1000,poll)
    root.protocol("WM_DELETE_WINDOW",root.quit)
    signal.signal(signal.SIGTERM,lambda *_:root.quit())
    try:root.mainloop()
    finally:session.stop()


if __name__=="__main__":
    main()
