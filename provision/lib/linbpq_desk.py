"""Local LinBPQ terminal. Only the explicit RF control starts the packet modem."""
import json
import os
from pathlib import Path
import queue
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

CALL=re.compile(r"[A-Z0-9]{1,6}(?:-(?:[1-9]|1[0-5]))?")
BINARY="/usr/lib/dxberry-linbpq/linbpq"


def config(st,settings,password,packet=18531,terminal=18532):
    call=st.get("call","").split("-")[0].upper()
    node=settings["node"];bbs=settings["bbs"];alias=settings["alias"];neighbor=settings.get("neighbor","")
    if not CALL.fullmatch(call) or not CALL.fullmatch(node) or not CALL.fullmatch(bbs) or node==bbs:
        raise ValueError("Choose distinct, valid node and board callsigns.")
    if any(x.split("-")[0]!=call for x in (node,bbs)):
        raise ValueError("The node and board must use your station callsign with distinct SSIDs.")
    if not re.fullmatch("[A-Z0-9]{1,6}",alias) or (neighbor and not CALL.fullmatch(neighbor)):
        raise ValueError("Use an alias of 1–6 letters/digits and a valid optional neighbor.")
    grid=st.get("grid") or ""
    if not re.fullmatch(r"[A-Ra-r]{2}\d{2}([A-Xa-x]{2})?",grid):grid="NONE"
    route="ROUTES:\n"+neighbor+",192,1\n***\n" if neighbor else ""
    return f"""SIMPLE
NODECALL={node}
NODEALIAS={alias}
LOCATOR={grid}
EnableM0LTEMap=0
BBS=1
NODE=1
BTINTERVAL=0
IDINTERVAL=0
NODESINTERVAL={10 if settings.get('announce') else 0}
MINQUAL=50
OBSINIT=6
OBSMIN=3
L3TIMETOLIVE=10
MAXHOPS=8
PORT
 PORTNUM=1
 ID=Station packet
 TYPE=ASYNC
 PROTOCOL=KISS
 IPADDR=127.0.0.1
 TCPPORT={packet}
 CHANNEL=A
 KISSOPTIONS=NOPARAMS
 QUALITY=192
 MAXFRAME=2
 FRACK=7000
 RESPTIME=1000
 RETRIES=6
 PACLEN=128
 MHEARD=Y
 NOKEEPALIVES=1
ENDPORT
PORT
 PORTNUM=2
 ID=Local operator
 DRIVER=Telnet
 CONFIG
 TCPPORT={terminal}
 IPV4=1
 IPV6=0
 CMS=0
 MAXSESSIONS=4
 LOGINPROMPT=Callsign:
 PASSWORDPROMPT=Password:
 USER=DESK,{password},{call},,SYSOP
ENDPORT
{route}APPLICATION 1,BBS,,{bbs},,255
LINMAIL
"""


def radio_config(st, rate):
    if rate not in ("300","1200") or st.get("ptt") not in ("cat","vox"):
        raise ValueError("Choose a supported packet rate and configure the radio PTT profile.")
    if not re.fullmatch(r"plughw:CARD=[A-Z][A-Z0-9]{0,11},DEV=0",st.get("device","")) or not re.fullmatch(r"127\.0\.0\.1:[0-9]{1,5}",st.get("rigctld","")):
        raise ValueError("The assigned station audio or CAT endpoint is unavailable.")
    call=st["call"].split("-")[0]
    if not CALL.fullmatch(call):raise ValueError("Set your station callsign first.")
    ptt="PTT RIG 2 "+st["rigctld"]+"\n" if st["ptt"]=="cat" else ""
    return f"ADEVICE {st['device']} {st['device']}\nCHANNEL 0\nMYCALL {call}\nMODEM {rate}\n{ptt}AGWPORT 0\nKISSPORT 18531\n"


class Terminal:
    def __init__(self,root,path):
        self.root=root;self.folder=path.parent;self.st=json.loads(path.read_text())
        self.node=self.radio=self.sock=None;self.token=0;self.messages=queue.Queue()
        self.saved=self.folder/"operator.json"
        prev=json.loads(self.saved.read_text()) if self.saved.exists() else {}
        self.pw=secrets.token_hex(16)
        call=self.st.get("call","").split("-")[0]
        root.title("LinBPQ packet node · "+self.st["label"])
        pane=ttk.Frame(root,padding=12);pane.pack(fill="both",expand=True);pane.columnconfigure(1,weight=1)
        self.fields={}
        for i,(key,label,default) in enumerate([("node","Node call",call+"-1"),("bbs","Bulletin board call",call+"-2"),("alias","Node alias",call[:6]),("neighbor","Fixed neighbor (optional)",""),("rate","Packet baud","300")]):
            ttk.Label(pane,text=label).grid(row=i,column=0,sticky="w")
            v=tk.StringVar(value=prev.get(key,default));self.fields[key]=v
            control=ttk.Combobox(pane,textvariable=v,values=("300","1200"),state="readonly") if key=="rate" else ttk.Entry(pane,textvariable=v)
            control.grid(row=i,column=1,sticky="ew")
        self.announce=tk.BooleanVar(value=prev.get("announce",False))
        ttk.Checkbutton(pane,text="Announce NET/ROM routes every 10 minutes while RF is enabled",variable=self.announce).grid(row=5,columnspan=2,sticky="w")
        bar=ttk.Frame(pane);bar.grid(row=6,columnspan=2,sticky="ew",pady=4)
        self.actions={}
        for i,(label,act) in enumerate([("Open local node",self.start),("Stop node",self.stop),
                                         ("Enable radio link",self.enable),("Disable radio link",self.disable)]):
            button=ttk.Button(bar,text=label,command=lambda f=act:self.guard(f))
            button.grid(row=i//2,column=i%2,padx=2,pady=2,sticky="ew")
            self.actions[label]=button
        bar.columnconfigure((0,1),weight=1)
        self.output=tk.Text(pane,height=10,width=38,wrap="word",state="disabled")
        self.output.grid(row=7,column=0,columnspan=2,sticky="nsew");pane.rowconfigure(7,weight=1)
        self.input=tk.StringVar()
        commands=ttk.Frame(pane);commands.grid(row=8,columnspan=2,sticky="ew");commands.columnconfigure(0,weight=1)
        ttk.Label(commands,text="Node command").grid(row=0,column=0,sticky="w")
        e=ttk.Entry(commands,textvariable=self.input);e.grid(row=1,column=0,sticky="ew")
        e.bind("<Return>",lambda _:self.guard(self.send))
        self.submit=ttk.Button(commands,text="Send command",command=lambda:self.guard(self.send))
        self.submit.grid(row=1,column=1,sticky="ew")
        self.controls()
        self.note("Open the local node, then enter BBS for mail and bulletins, NODES for destinations, or ? for commands. Choose Enable radio link when you want other stations to reach this node.")
        self.root.protocol("WM_DELETE_WINDOW",self.close);self.root.after(180,self.poll)

    def controls(self):
        live = self.node is not None and self.node.poll() is None
        rf = self.radio is not None and self.radio.poll() is None
        for label,enabled in (("Open local node",not live),("Stop node",live),
                              ("Enable radio link",live and not rf),("Disable radio link",rf)):
            self.actions[label].state(["!disabled" if enabled else "disabled"])
        self.submit.state(["!disabled" if self.sock else "disabled"])

    def guard(self,action):
        try:action()
        except (ValueError,OSError,subprocess.SubprocessError) as exc:self.note(str(exc))

    def note(self,s):
        self.output.configure(state="normal");self.output.insert("end",s+"\n");self.output.see("end")
        if int(self.output.index("end-1c").split(".")[0])>400:self.output.delete("1.0","41.0")
        self.output.configure(state="disabled")

    def start(self):
        if self.node and self.node.poll() is None:raise ValueError("The local node is already running.")
        settings={k:v.get().strip().upper() for k,v in self.fields.items()};settings["announce"]=self.announce.get()
        text=config(self.st,settings,self.pw)
        (self.folder/"bpq32.cfg").write_text(text)
        temp=self.saved.with_suffix(".tmp");temp.write_text(json.dumps(settings));os.replace(temp,self.saved)
        self.settings=settings;self.token+=1
        log=open(self.folder/"startup.log","w")
        try:self.node=subprocess.Popen([BINARY,"-c",str(self.folder),"-d",str(self.folder),"-l",str(self.folder)],cwd=self.folder,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
        finally:log.close()
        threading.Thread(target=self.connect,args=(self.token,),daemon=True).start()

    def connect(self,token):
        try:
            for _ in range(80):
                if token!=self.token:return
                try:s=socket.create_connection(("127.0.0.1",18532),.5);break
                except OSError:time.sleep(.15)
            else:raise ValueError("Node terminal did not start. Check startup.log in the node directory.")
            with s:
                s.settimeout(1);buf=b"";stage=0
                while token==self.token:
                    try:data=s.recv(4096)
                    except socket.timeout:continue
                    if not data:break
                    if stage<3:
                        buf=(buf+data)[-4096:]
                        if stage==0 and b"callsign:" in buf.lower():s.sendall(b"DESK\r\n");buf=b"";stage=1
                        if stage==1 and b"password:" in buf.lower():s.sendall((self.pw+"\r\n").encode());buf=b"";stage=2
                        if stage==2 and b"telnet server" in buf.lower():
                            stage=3;self.sock=s
                            self.messages.put((token,"Local terminal connected."))
                    else:self.messages.put((token,data.decode(errors="replace").replace(self.pw,"").replace("\r","").strip()))
        except (ValueError,OSError) as exc:self.messages.put((token,str(exc)))
        finally:
            if token==self.token:self.sock=None

    def send(self):
        if not self.sock:raise ValueError("Open the local node first.")
        command=self.input.get()
        if len(command)>250 or any(ord(c)<32 for c in command):raise ValueError("Enter one terminal line (250 characters maximum).")
        self.sock.sendall((command+"\r\n").encode());self.input.set("");self.note("> "+command)

    def enable(self):
        if self.radio and self.radio.poll() is None:return
        if not self.node or self.node.poll() is not None:raise ValueError("Open the local node first.")
        data=radio_config(self.st,self.settings["rate"])
        if not messagebox.askokcancel("Enable packet radio","The node can transmit replies to callers, mail and configured route announcements. Enable the assigned radio now?",parent=self.root):return
        f=self.folder/"direwolf.conf";f.write_text(data)
        log=open(self.folder/"packet.log","w")
        try:self.radio=subprocess.Popen(["direwolf","-t","0","-c",str(f)],cwd=self.folder,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
        finally:log.close()
        self.note("Packet modem starting. Enter PORTS or MHEARD in the terminal.")

    @staticmethod
    def end(proc):
        if proc and proc.poll() is None:
            proc.terminate()
            try:proc.wait(3)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(3)

    def disable(self):
        if self.radio:
            self.end(self.radio);self.radio=None
            if self.st.get("ptt")=="cat":subprocess.run(["rigctl","-m","2","-r",self.st["rigctld"],"T","0"],check=True,timeout=2,capture_output=True)
            self.note("Packet RF disabled. The local node is available.")

    def stop(self):
        try:self.disable()
        finally:
            self.token+=1
            if self.sock:self.sock.close();self.sock=None
            self.end(self.node);self.node=None
        self.note("Local node stopped.")

    def poll(self):
        while not self.messages.empty():
            token,line=self.messages.get_nowait()
            if token==self.token and line:self.note(line)
        if self.radio and self.radio.poll() is not None:self.guard(self.disable)
        if self.node and self.node.poll() is not None:self.note("Node exited. Check startup.log.");self.guard(self.stop)
        self.controls()
        self.root.after(180,self.poll)

    def close(self):
        try:self.guard(self.stop)
        finally:self.root.destroy()


if __name__=="__main__":
    os.umask(0o077)
    win=tk.Tk();desk=Terminal(win,Path(sys.argv[1]));signal.signal(signal.SIGTERM,lambda *_:desk.close());win.mainloop()
