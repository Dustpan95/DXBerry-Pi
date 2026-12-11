"""Three native LinBPQ instances share only adjacent KISS links; all external networking is absent."""
import faulthandler
faulthandler.enable()
faulthandler.dump_traceback_later(65,repeat=True)
print("Starting isolated ARM64 operating test.",flush=True)
import asyncio
import os
from pathlib import Path
import re
import socket
import sys
import tempfile
import time
import tkinter as tk

sys.path.insert(0,"/src/provision/lib")
from linbpq_desk import BINARY, Terminal, config, radio_config

CALLS=("K1AAA","K2BBB","K3CCC")
assert {n for _,n in socket.if_nameindex()}=={"lo"}


async def read_until(reader, expected, seconds):
    data=b""
    deadline=time.monotonic()+seconds
    while expected.lower() not in data.lower():
        try:
            chunk=await asyncio.wait_for(reader.read(4096),max(.05,deadline-time.monotonic()))
        except TimeoutError as exc:
            raise TimeoutError(f"Waiting for {expected!r}. Last terminal output: {data[-450:]!r}") from exc
        if not chunk:raise EOFError(str(data[-300:]))
        data=(data+chunk)[-16000:]
    return data


async def login(port):
    for _ in range(100):
        try:r,w=await asyncio.open_connection("127.0.0.1",port);break
        except OSError:await asyncio.sleep(.2)
    else:raise RuntimeError("Node terminal unavailable")
    await read_until(r,b"callsign:",8);w.write(b"DESK\r\n")
    await read_until(r,b"password:",8);w.write(b"fixturepassword\r\n");await w.drain()
    await read_until(r,b"Telnet Server",8)
    return r,w


async def trial(root):
    ports={}; received=[0,0,0]; servers=[]; children=[]; logs=[]
    async def cable(i,r,w):
        ports[i]=w
        try:
            while raw:=await r.read(8192):
                for j in (i-1,i+1):
                    if j in ports:
                        ports[j].write(raw);await ports[j].drain();received[j]+=len(raw)
        except (ConnectionError,OSError):pass
        finally:
            if ports.get(i) is w:del ports[i]
            w.close()
    try:
        for i,call in enumerate(CALLS):
            servers.append(await asyncio.start_server(lambda r,w,i=i:cable(i,r,w),"127.0.0.1",18531+10*i))
            area=root/call;area.mkdir()
            st=dict(call=call,grid="FN31",radio="fixture",label="Bench",ptt="none")
            opts=dict(node=call+"-1",bbs=call+"-2",alias=call,neighbor="",rate="300",announce=True)
            data=config(st,opts,"fixturepassword",18531+10*i,18532+10*i)
            (area/"bpq32.cfg").write_text(data.replace("NODESINTERVAL=10","NODESINTERVAL=1"))
            logs.append((area/"out").open("w"))
            children.append(await asyncio.create_subprocess_exec(BINARY,"-c",str(area),"-d",str(area),"-l",str(area),
                cwd=area,stdin=asyncio.subprocess.DEVNULL,stdout=logs[-1],stderr=logs[-1]))
        print("Three native nodes started, opening operator terminals.",flush=True)
        a,aw=await login(18532)
        b,bw=await login(18542)
        c,cw=await login(18552)
        for _ in range(200):
            if len(ports)==3: break
            await asyncio.sleep(.1)
        assert len(ports)==3, f"Only KISS stations {list(ports)} connected"
        for w in (aw,bw,cw):
            w.write(b"SENDNODES 1\r\n"); await w.drain()
        await asyncio.sleep(2)
        bw.write(b"SENDNODES 1\r\n"); await bw.drain()
        cw.write(b"BBS\r\n");await cw.drain()
        await read_until(c,b"Please enter your Name",25)
        cw.write(b"Station C\r\n");await cw.drain()
        cw.write(b"SB ALL\r\n");await cw.drain()
        await read_until(c,b"Enter Title",20)
        cw.write(b"Evening net report\r\n");await cw.drain()
        await read_until(c,b"Enter Message Text",15)
        cw.write(b"The linked station received the bulletin.\r\n/EX\r\n");await cw.drain()
        receipt=await read_until(c,b" Size:",20)
        ident=re.search(rb"Message:\s*([0-9]+)",receipt,re.I)
        assert ident, receipt
        cw.write(b"LB\r\n");await cw.drain()
        await read_until(c,b"Evening net report",15)
        cw.write(b"R "+ident[1]+b"\r\n");await cw.drain()
        await read_until(c,b"The linked station received the bulletin.",15)
        print("Posted, listed and read back bulletin",ident[1].decode(),"on the native board.",flush=True)
        # Query the real node's directory until the remote destination has crossed the relay.
        for _ in range(35):
            aw.write(b"NODES\r\n");await aw.drain()
            try:
                await read_until(a,b"K3CCC",5);break
            except TimeoutError:pass
        else:raise RuntimeError(f"Node A did not learn C via B. KISS bytes delivered {received}")
        aw.write(b"C K3CCC-1\r\n");await aw.drain()
        connected=await read_until(a,b"Connected to",55)
        aw.write(b"INFO\r\n");await aw.drain()
        assert b"K3CCC" in (connected+await read_until(a,b"K3CCC",20)).upper()
        assert all(received)
        print("A reached C through the middle NET/ROM station. KISS bytes delivered:",received,flush=True)
        aw.close();bw.close();cw.close()
    except BaseException:
        for call in CALLS:
            f=root/call/"out"
            if f.exists():print(call,f.read_text(errors="replace")[-2000:],flush=True)
        raise
    finally:
        for proc in children:
            if proc.returncode is None:proc.terminate()
        for proc in children:
            try:await asyncio.wait_for(proc.wait(),4)
            except TimeoutError:proc.kill();await proc.wait()
        for server in servers:
            server.close()
            server.abort_clients()
            await asyncio.wait_for(server.wait_closed(),3)
        for f in logs:f.close()


with tempfile.TemporaryDirectory() as td:
    import json
    p=Path(td)
    path=p/"radio.json";path.write_text(json.dumps({"call":"K1AAA","label":"Bench","grid":"FN31"}))
    win=tk.Tk();desk=Terminal(win,path);win.update();assert not desk.node and not desk.radio
    assert desk.actions["Enable radio link"].instate(["disabled"]) and desk.submit.instate(["disabled"])
    win.destroy()
    asyncio.run(trial(p))
