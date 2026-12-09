"""A file reaches another native modem through a gateway broadcast and an addressed session."""
import asyncio
import base64
import hashlib
from pathlib import Path
import time
from types import SimpleNamespace

from mercury_gateway_chat import request
from mercury_gateway_discovery import kiss_frames, kiss_frame
from mercury_gateway_files import Codec, Receiver, local, save


async def exchange(st, rd, ctrl, data, tx, peer_rx, peer_tx, until, wait_for):
    import json
    body = bytes([0,10,13,127,128,255])*7
    name = "Field bulletin.bin"
    ident = save(st,name,body,"outgoing")
    codec = Codec()
    other = SimpleNamespace(home=st.home/"fixture",runtime=st.runtime)
    other.home.mkdir()
    receiver = Receiver(codec,other)
    async def act(action,**kw):
        live=st.report()["live"]
        await asyncio.to_thread(request,st,json.dumps(dict(action=action,visit=live["visit"],session=live["keyboard"]["session"],**kw)).encode())
    try:
        await wait_for(lambda: st.report()["live"].get("transfers",{}).get("mode")=="DATAC3" and
                       not st.report()["live"]["keyboard"]["unavailable"],time.monotonic()+65,"DATAC3 home channel")
        await act("file-broadcast",file=ident,seconds=120)
        async def recovered():
            async for command, frame in kiss_frames(peer_rx):
                if command != 2:
                    continue
                print("Peer received file frame", command, len(frame), frame[:6].hex(),flush=True)
                receiver.feed(frame)
                if local(other,{"action":"list"})["files"]:
                    return
        await asyncio.wait_for(recovered(),125)
        row=local(other,{"action":"list"})["files"][0]
        got=local(other,dict(action="download",id=row["id"],box="received"))
        assert got["name"]==name and base64.b64decode(got["data"])==body
        await wait_for(lambda: not st.report()["live"]["transfers"]["running"],time.monotonic()+35,"end of broadcast")
        # Reverse the direction using the upstream encoder and the peer's own broadcast socket.
        for frame in codec.frames("Peer.txt",b"A public bulletin",1):
            peer_tx.write(kiss_frame(frame, command=3))
        await peer_tx.drain()
        await wait_for(lambda: any(r["name"]=="Peer.txt" and r["box"]=="received" for r in local(st,{"action":"list"})["files"]),
                       time.monotonic()+75,"gateway broadcast receive")
        print("Separate native Mercury stations recovered broadcast files in both directions.",flush=True)
        ctrl.write(b"CONNECT K2ABC W1XYZ\r")
        await asyncio.wait_for(until("CONNECTED "),160)
        await asyncio.wait_for(data.readuntil(b"HELP.\r"),90)
        await act("join")
        await asyncio.wait_for(data.readuntil(b"keyboard.\r"),60)
        await act("file-send",file=ident)
        offer=(await asyncio.wait_for(data.readuntil(b"\r"),90)).decode().strip()
        assert offer=="DXBF1 OFFER "+hashlib.sha256(body).hexdigest()+" "+str(len(body))+" "+name,offer
        digest=hashlib.sha256(body).hexdigest().encode()
        tx.write(b"DXBF1 READY "+digest+b"\r")
        raw=await asyncio.wait_for(data.readuntil(b"DXBF1 END "+digest+b"\r"),100)
        chunks=[base64.b64decode(line[11:]) for line in raw.split(b"\r") if line.startswith(b"DXBF1 DATA ")]
        assert b"".join(chunks)==body
        tx.write(b"DXBF1 RECEIVED "+digest+b"\r")
        await wait_for(lambda:"Receiver confirmed" in st.report()["live"]["transfers"]["direct"],time.monotonic()+85,"addressed receipt")
        print("Addressed binary transfer returned a matching recipient SHA-256 receipt.",flush=True)
    finally:
        receiver.close()
