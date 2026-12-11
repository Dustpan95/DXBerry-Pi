"""Native experimental modem operating desk. The DXBerry radio session owns the hardware."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import queue
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import messagebox, ttk

KIT=Path("/usr/lib/dxberry-hfmodem")
MODES={"Shrike · PACTOR-III":"pactor","Brubru · Robust Packet":"rpr","Kestrel · VARA HF":"vara","Besra · ARDOP":"ardop"}
CALL=re.compile(r"[A-Z0-9]{3,7}(?:-(?:[0-9]|1[0-5]))?")
uc=json.dumps


def setup_radio(wiring, selection, transmitting):
    mode=selection["mode"]
    center=int(selection["center"])
    if mode not in MODES.values() or not 1000000<=center<=30000000:
        raise ValueError("Set the published HF channel center between 1 and 30 MHz.")
    match=re.fullmatch(r"127\.0\.0\.1:(\d+)",wiring["rigctld"])
    if not match or not 1<=int(match[1])<=65535:
        raise ValueError("This profile needs its assigned CAT service.")
    if transmitting and (wiring["ptt"]!="cat" or not CALL.fullmatch(wiring.get("call") or "")):
        raise ValueError("Transmit requires a station callsign and a radio profile with managed PTT.")
    licence=selection["licence"]
    if licence not in ("technician","general","advanced","extra","receive only"):
        raise ValueError("Choose a license profile.")
    if licence=="receive only" and transmitting:
        raise ValueError("Choose the applicable transmit profile first.")
    policy='regulatory = "unregulated"\nbecause = "Receive monitor only"' if licence=="receive only" else 'regulatory = "part97"\nlicence = '+uc(licence)
    bw=str(selection["bandwidth"])
    protocols={"pactor":'host = "ptc"', "rpr":'host = "kiss"\nport = 18610',
               "vara":'host = "vara"\ncmd_port = 18620\ndata_port = 18621',
               "ardop":'host = "ardop"\ncmd_port = 18630\ndata_port = 18631'}
    if mode in ("ardop","vara"):
        allowed=("200","500","1000","2000") if mode=="ardop" else ("500","2300","2750")
        if bw not in allowed:
            raise ValueError("Choose the gateway bandwidth from "+", ".join(allowed)+" Hz.")
        protocols[mode]+="\nbandwidth = "+uc(bw)
    power=float(selection["power"] or (0 if transmitting else 1))
    if not 0 < power <= 1500:
        raise ValueError("Enter the configured transmitter power in watts.")
    return f'''schema = 1
[station]
mycall = {uc(wiring.get("call") or "")}
grid = {uc(wiring.get("grid") or "")}
port = 18637
control = "local"
{policy}
transmit = {str(transmitting).lower()}
[rig]
model = "generic"
cat = "rigctld"
host = "127.0.0.1"
port = {int(match[1])}
mode = "PKTUSB"
centre_hz = {center}
power_w = {power}
max_key_s = 30
[rig.ptt]
backend = "cat"
[audio]
input = "dxberry_station"
output = "dxberry_station"
rate = 48000
[protocols.{mode}]
enabled = true
listen = false
{protocols[mode]}
'''


class Desk:
    def __init__(self, root, path):
        self.root=root
        self.path=path
        self.wiring=json.loads(path.read_text())
        self.child=self.lock=self.runtime=self.reader=self.sock=None
        self.log=queue.Queue()
        self.armed=False
        self.closing=False
        self.abort_timer=None
        saved=path.with_name("operator.json")
        prefs=json.loads(saved.read_text()) if saved.exists() else {}
        self.fields={}
        self.inputs={}
        root.title("Experimental HF modem desk · "+self.wiring["label"])
        area=ttk.Frame(root,padding=14)
        area.pack(fill="both",expand=True)
        area.columnconfigure(1,weight=1)
        for i,(key,label,choices,default) in enumerate([
            ("mode","Modem",list(MODES),next(iter(MODES))),
            ("center","Channel center (Hz)",None,""),("bandwidth","Channel bandwidth (Hz)",["200","500","1000","2000","2300","2750"],"500"),
            ("licence","Transmit profile",["receive only","technician","general","advanced","extra"],"receive only"),
            ("power","Radio power (W)",None,""),("peer","Destination callsign",None,"")]):
            ttk.Label(area,text=label).grid(column=0,row=i,sticky="w",pady=3)
            val=tk.StringVar(value=prefs.get(key,default))
            widget=ttk.Combobox(area,textvariable=val,values=choices,state="readonly") if choices else ttk.Entry(area,textvariable=val)
            widget.grid(column=1,row=i,sticky="ew",pady=3);self.fields[key]=val
            self.inputs[key]=widget
        self.actions = {}
        actions = ttk.Frame(area)
        actions.grid(column=0,row=6,columnspan=2,sticky="ew",pady=5)
        for i,(title,cmd) in enumerate((("Test without radio","bench"),("Listen on radio","listen"),
                                         ("Exchange Winlink mail","exchange"),("Stop session","stop"))):
            button=ttk.Button(actions,text=title,command=lambda c=cmd:self.action(c))
            button.grid(row=i//2,column=i%2,sticky="ew",padx=2,pady=2)
            self.actions[cmd]=button
        actions.columnconfigure((0,1),weight=1)
        self.message=tk.StringVar()
        self.packet_form=ttk.LabelFrame(area,text="Robust Packet message",padding=4)
        self.packet_form.grid(column=0,columnspan=2,row=7,sticky="ew")
        self.packet_form.columnconfigure(0,weight=1)
        ttk.Entry(self.packet_form,textvariable=self.message).grid(column=0,row=0,sticky="ew")
        self.send_button=ttk.Button(self.packet_form,text="Send text",command=self.send)
        self.send_button.grid(column=1,row=0)
        self.fields["mode"].trace_add("write",lambda *_:self.controls())
        self.controls()
        self.output=tk.Text(area,height=9,width=35,wrap="word",state="disabled")
        self.output.grid(column=0,row=9,columnspan=2,sticky="nsew");area.rowconfigure(9,weight=1)
        self.note("Select a modem. Bench test runs locally. Listen uses the selected radio. Enter the published center frequency for live operation.")
        self.root.protocol("WM_DELETE_WINDOW",self.close)
        self.root.after(150,self.poll)

    def controls(self):
        packet = MODES.get(self.fields["mode"].get()) == "rpr"
        for key,widget in self.inputs.items():
            editable = self.child is None or (key == "peer" and packet)
            widget.state(["!disabled" if editable else "disabled"])
        self.actions["exchange"].configure(text="Enable packet sending" if packet else "Exchange Winlink mail")
        for command,button in self.actions.items():
            enabled = bool(self.child) if command == "stop" else not self.child
            button.state(["!disabled" if enabled else "disabled"])
        if packet:
            self.packet_form.grid()
        else:
            self.packet_form.grid_remove()
        self.send_button.state(["!disabled" if self.armed and self.sock and getattr(self,"packet",False) else "disabled"])

    def note(self,text):
        self.output.configure(state="normal")
        self.output.insert("end",text+"\n")
        if int(self.output.index("end-1c").split(".")[0])>250:
            self.output.delete("1.0","31.0")
        self.output.see("end");self.output.configure(state="disabled")

    def action(self,name):
        if name=="stop":
            self.stop()
            return
        if self.child is not None:
            self.note("Stop the current session first.")
            return
        raw={k:v.get().strip() for k,v in self.fields.items()}
        try:
            selection=dict(raw,mode=MODES[raw["mode"]])
            mode=selection["mode"];peer=raw["peer"].upper()
            if name=="exchange" and (not CALL.fullmatch(peer) and mode!="rpr"):
                raise ValueError("Enter the gateway callsign, including SSID when listed.")
            work=self.path.parent
            self.runtime=tempfile.TemporaryDirectory(prefix="hf-session-",dir=os.environ.get("XDG_RUNTIME_DIR") or None)
            private=Path(self.runtime.name)
            env=dict(os.environ,PYTHONPATH=str(KIT),HFMODEM_RIG="generic",OPENBLAS_NUM_THREADS="1")
            cfg=private/"station.toml"
            args=[sys.executable,"-m","hfmodem"]
            if name=="bench":
                args=[sys.executable,str(Path(__file__).resolve()),"bench",mode,self.wiring.get("call") or "N0LAB",peer or "K2LAB"]
            else:
                cfg.write_text(setup_radio(self.wiring,selection,name=="exchange"))
                from hfmodem.core import config
                config.load(cfg,environ=env)
                alsa=private/"asound.conf"
                alsa.write_text('</usr/share/alsa/alsa.conf>\npcm.dxberry_station { type pulse hint { show on description "DXBerry radio session" } }\n')
                env.update(ALSA_CONFIG_PATH=str(alsa),HFMODEM_STATION=str(cfg),RIGCTLD_PORT=self.wiring["rigctld"].split(":")[1])
                if name=="exchange":
                    if not messagebox.askokcancel("Enable transmit",f"{self.wiring['label']} may tune to {int(raw['center'])-1500} Hz and briefly key during modem checks. Continue?", parent=self.root):
                        self.cleanup();return
                if name=="listen" or mode=="rpr":
                    args.extend(["station",str(cfg)])
                else:
                    home=Path.home()
                    canonical=home/".config/pat/config.json"
                    account=json.loads(canonical.read_text())
                    if account.get("mycall","").upper()!=self.wiring["call"] or not account.get("secure_login_password"):
                        raise ValueError("Save the matching callsign and secure login in Winlink Mail first.")
                    self.lock=os.open(canonical.parent,os.O_RDONLY|os.O_DIRECTORY)
                    try:fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    except BlockingIOError:raise ValueError("Another Pat session owns the mailbox.") from None
                    secret=private/"password";secret.write_text(account["secure_login_password"]);secret.chmod(0o600)
                    env["WINLINK_PASSWORD_FILE"]=str(secret)
                    args.extend(["pat",mode,peer,"--station",str(cfg),"--pat-bin",str(KIT/"pat"),"--mbox",str(home/".local/share/pat/mailbox")])
            temp=work/"operator.tmp";temp.write_text(json.dumps(raw));os.replace(temp,work/"operator.json")
            self.armed=name=="exchange"
            self.child=subprocess.Popen(args,env=env,cwd=work,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors="replace")
            self.packet=mode=="rpr" and name!="bench"
            self.reader=threading.Thread(target=self.logs,args=(self.child,),daemon=True);self.reader.start()
            self.note(raw["mode"]+" · "+name)
        except (ValueError,OSError,KeyError) as exc:
            self.note(str(exc));self.cleanup()

    def logs(self,child):
        for line in child.stdout:
            if self.log.qsize()<150:self.log.put(line.strip()[:400])

    def send(self):
        if not self.child or not self.armed or not self.packet or not self.sock:
            self.note("Enable a live Brubru packet session before sending.");return
        try:
            from hfmodem.ax25.frame import ui_frame
            from hfmodem.ax25.kiss import encode
            target=self.fields["peer"].get().strip().upper()
            payload=self.message.get().encode()
            if not CALL.fullmatch(target) or not 1<=len(payload)<=128:raise ValueError("Enter a destination callsign and 1 to 128 bytes of text.")
            self.sock.sendall(encode(ui_frame(self.wiring["call"],target,payload)))
            self.note("Submitted to packet modem · "+target);self.message.set("")
        except (OSError,ValueError) as exc:self.note(str(exc))

    def poll(self):
        while not self.log.empty():
            self.note(self.log.get_nowait())
        if self.child:
            if self.child.poll() is not None:
                self.note("Process ended with status "+str(self.child.returncode))
                self.child=None;self.cleanup()
            elif self.packet:
                self.receive()
        if self.closing and not self.child:
            self.root.destroy();return
        self.controls()
        self.root.after(200,self.poll)

    def receive(self):
        from hfmodem.ax25.kiss import Parser
        from hfmodem.ax25.frame import parse
        if self.sock is None:
            try:self.sock=socket.create_connection(("127.0.0.1",18610),.08)
            except OSError:return
            self.sock.setblocking(False);self.parser=Parser()
        try:
            raw=self.sock.recv(8192)
            if not raw:raise ConnectionError()
            for _,cmd,frame in self.parser.feed(raw):
                if cmd==0:
                    try:self.note(str(parse(frame))[:400])
                    except (ValueError,IndexError):continue
        except BlockingIOError:pass
        except OSError:self.sock.close();self.sock=None

    def stop(self):
        if self.child and self.child.poll() is None and self.abort_timer is None:
            self.child.terminate()
            self.abort_timer=self.root.after(6500,self.force_stop)
            self.note("Stopping modem and releasing the transmitter.")

    def force_stop(self):
        self.abort_timer=None
        if self.child and self.child.poll() is None:
            self.closing=True
            self.child.kill()

    def cleanup(self):
        if self.abort_timer is not None:self.root.after_cancel(self.abort_timer);self.abort_timer=None
        if self.sock:self.sock.close();self.sock=None
        if self.armed:
            try:subprocess.run(["rigctl","-m","2","-r",self.wiring["rigctld"],"T","0"],timeout=2,check=True,capture_output=True)
            except (OSError,subprocess.SubprocessError):self.note("CAT did not confirm PTT release. Check radio status.")
            self.armed=False
        if self.lock is not None:os.close(self.lock);self.lock=None
        if self.runtime:self.runtime.cleanup();self.runtime=None

    def close(self):
        self.closing=True;self.stop()


def bench(mode,call,peer):
    if mode=="rpr":
        from hfmodem.ax25.frame import ui_frame
        from hfmodem.brubru import rx,tx
        frame=ui_frame(call,peer,b"DXBerry isolated packet test")
        burst,=tx.transmit([frame],0)
        assert list(rx.receive(burst.audio,centre=1500)[0].frames)==[frame]
        print("Recovered the complete AX.25 packet from generated Robust Packet audio.");return
    subprocess.run([sys.executable,"-m","hfmodem","mail","--protocol",mode,"--mycall",call,"--gateway",peer,"--fetch"],check=True)


if __name__=="__main__":
    sys.path.insert(0,str(KIT))
    if sys.argv[1]=="bench":bench(*sys.argv[2:])
    else:
        root=tk.Tk();desk=Desk(root,Path(sys.argv[1]));signal.signal(signal.SIGTERM,lambda *_:desk.close());root.mainloop()
