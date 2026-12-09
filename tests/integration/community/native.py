"""Run the upstream GUIs and two physical-modem processes with virtual sound cards."""
import asyncio
import faulthandler
faulthandler.dump_traceback_later(90, repeat=True)
import json
import os
from pathlib import Path
import socket
import subprocess as sp
import tempfile
import time
import urllib.request

from ardop_mesh_host import clear_frame, envelope, read_frame, unpack
from community_desk import mesh_profile
from mesh_config import MeshNodeConfig
from mesh_node import MeshNode

assert {n for _,n in socket.if_nameindex()} == {"lo"}


def routes():
    adjacent={0:[1],1:[0,2],2:[1]}
    nodes={}; received=[]
    class Air:
        def __init__(self,index): self.index=index
        def send(self,frame):
            assert unpack(envelope(frame))==frame
            for peer in adjacent[self.index]:
                callbacks[peer](frame)
        def stop(self): pass
        def start(self): pass
        def get_metrics(self): return {}
    from config_loader import load_mesh_node_config
    callbacks={}
    for n,call in enumerate(["K1AAA","K2BBB","K3CCC"]):
        cfg=load_mesh_node_config(mesh_profile(call,"N9XYZ",18519,True,Path("/tmp")))
        def link(callback,n=n):
            callbacks[n]=callback
            return Air(n)
        nodes[n]=MeshNode(cfg,link,lambda origin,dest,seq,body,n=n:received.append((n,body)))
    # Let each station advertise on its local link before sending routed traffic.
    for i,node in nodes.items():
        Air(i).send(node._build_ogm_payload())
    payload=b"HF relay delivery"
    nodes[0].send_application_data(b"K3CCC\0\0\0",payload)
    assert received.count((2,payload))==1,received
    print("Three upstream mesh nodes relayed the cleartext payload over adjacent links only.",flush=True)


async def peer_port(port):
    for _ in range(120):
        try:return await asyncio.open_connection("127.0.0.1",port)
        except OSError:await asyncio.sleep(.2)
    raise TimeoutError(f"Port {port} unavailable")


async def audio(root):
    from ardop_mesh_host import run
    tasks=[]; procs=[]; logs=[]; writers=[]
    try:
        for n,(call,base) in enumerate([("K1AAA",19850),("K2BBB",19860)]):
            outbound,inbound=(("LINKA","LINKB") if n==0 else ("LINKB","LINKA"))
            logs.append((root/(call+".log")).open("wb"))
            proc=sp.Popen(["/usr/local/bin/ardopcf","-m",str(base),"pulse","pulse"],
                          env=dict(os.environ,PULSE_SINK=outbound,PULSE_SOURCE=inbound+".monitor"),
                          stdin=sp.DEVNULL,stdout=logs[-1],stderr=sp.STDOUT)
            procs.append(proc)
            _,probe=await peer_port(base);probe.close();await probe.wait_closed()
            await asyncio.sleep(.5)
            cfg={"call":call,"ptt":"vox","rigctld":""}
            tasks.append(asyncio.create_task(run(cfg,True,base+2,base+1,base)))
        a,aw=await peer_port(19852);b,bw=await peer_port(19862)
        writers.extend([aw,bw])
        await asyncio.sleep(2)  # allow both real receive filters to fill before the first burst
        raw=bytes([1,0,0,4])+b"K1AAA\0\0\0"+bytes([0,0,0,1])+b"K2BBB\0\0\0"+b"\0\0\0\1"+b"RF mailbox test"
        assert clear_frame(raw)
        aw.write(len(raw).to_bytes(2,"big")+raw);await aw.drain()
        assert await asyncio.wait_for(read_frame(b,1024),100)==raw
        print("Two independent ardopcf processes exchanged the complete mesh frame over virtual audio.",flush=True)
    finally:
        for w in writers:w.close()
        for t in tasks:t.cancel()
        outcomes=await asyncio.gather(*tasks,return_exceptions=True)
        for p in procs:p.terminate()
        for p in procs:
            try:p.wait(4)
            except sp.TimeoutExpired:p.kill();p.wait()
        for f in logs:
            f.close();print(Path(f.name).read_text(errors="replace")[-4800:])
        for outcome in outcomes:
            if isinstance(outcome,Exception): raise outcome


def window(title,proc):
    for _ in range(120):
        if proc.poll() is not None: raise RuntimeError(f"{title} exited with {proc.returncode}")
        if title.lower() in sp.check_output(["xwininfo","-root","-tree"],text=True).lower():return
        time.sleep(.2)
    raise TimeoutError(title+" window did not open: "+sp.check_output(["xwininfo","-root","-tree"],text=True)[-1800:])


def screens(root):
    cfg=mesh_profile("K1AAA","K2BBB",18521,False,root)
    cfg["ardop"]["enabled"]=False
    (root/"config.yaml").write_text(json.dumps(cfg))
    p=sp.Popen(["python3","/upstream/ardopmesh/GUI.py"],cwd=root)
    try:window("Mesh",p)
    finally:p.terminate();p.wait(6)
    mail=sp.Popen(["python3","-m","js8mail.tools.app","--ui-port","19876","--tx-mode","observe",
                   "--database",str(root/"mail.sqlite"),"--route-hints-url",""])
    try:
        for i in range(40):
            try:
                with urllib.request.urlopen("http://127.0.0.1:19876/api/status",timeout=2) as response:
                    assert json.load(response)["tx_mode"]=="observe"
                break
            except OSError:time.sleep(.2)
        else:raise RuntimeError("JS8Mail mailbox unavailable")
    finally:mail.terminate();mail.wait(8)
    fldigi=sp.Popen(["fldigi","--config-dir",str(root/"fldigi")+"/","--xmlrpc-server-port","19877"])
    hrrm=sp.Popen(["/opt/hrrm/bin/python","/upstream/hrrm/hrrm.py","--opmode=fldigi","--fldigi=127.0.0.1:19877","--listenonly=true"],cwd="/upstream/hrrm")
    try:window("Ham Radio Relay Messenger",hrrm)
    finally:
        for child in (hrrm,fldigi):child.terminate()
        for child in (hrrm,fldigi):
            try:child.wait(3)
            except sp.TimeoutExpired:child.kill();child.wait()
    print("Native ARDOP Mesh, HRRM and the JS8Mail mailbox opened in isolation.",flush=True)


with tempfile.TemporaryDirectory() as td:
    root=Path(td)
    print("Checking adjacent routes", flush=True)
    routes()
    print("Opening community station screens", flush=True)
    screens(root)
    print("Starting virtual ARDOP audio exchange", flush=True)
    asyncio.run(audio(root))
