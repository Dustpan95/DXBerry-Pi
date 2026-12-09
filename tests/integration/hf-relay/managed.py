#!/usr/bin/env python3
"""Exercise the shipping DXBerry control and packet gate against a separate native hm node."""
import asyncio
import contextlib
import os
from pathlib import Path
import sys
import tempfile
import socket

from chain import Station, CALLS, wait
from channel import Channel
from hfrelay import Desk, HM


async def run(root, clean):
    os.environ.update(HOME=str(root), HFRELAY_CALL=CALLS[1], HFRELAY_OWNER="hfpacket", HFRELAY_CAN_TX="true")
    desk = Desk("bench")
    desk.runtime = root / "runtime"
    desk.runtime.mkdir()
    channel = Channel()
    peer = Station(HM, root / "peer", CALLS[0], channel.endpoint(0, clean))
    clean.callback(peer.stop)
    port = channel.endpoint(1, clean)
    desk.prepare(dict(transmit=False, relay=False))
    import subprocess
    _, directory = desk.profile()
    own_line = subprocess.check_output([HM,"--config",str(directory / "station.toml"),"whoami"],text=True).strip()
    peer.cli("trust","add",own_line)
    await asyncio.to_thread(peer.start)

    async def observe(action, timeout=65):
        return await asyncio.to_thread(wait, action.__name__, action, timeout)

    def active():
        try:
            result=desk.operate("status", {})
            return result if result.get("connected") else None
        except (FileNotFoundError, OSError, ValueError):
            return None

    async def stop(task):
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=8)

    task=asyncio.create_task(desk.serve(port))
    try:
        state=await observe(active)
        print("Managed receive monitor attached to the packet link.", flush=True)
        assert not state["transmit"] and state["identity"]==own_line
        await asyncio.to_thread(desk.operate,"trust",{"identity":peer.identity})
        try:
            await asyncio.to_thread(desk.operate,"send",{"to":peer.call,"text":"Monitor must reject sends."})
        except ValueError:
            pass
        else:
            raise AssertionError("Receive monitor accepted a transmit request")
        def heard():
            return any(h["station"]==peer.call for h in desk.operate("status",{})["heard"])
        await observe(heard,120)
        assert channel.count[1,0]==0
        print("Receive monitor heard an independent beacon with zero outbound KISS frames.",flush=True)
    finally:
        await stop(task)

    desk.prepare(dict(transmit=True,relay=False))
    task=asyncio.create_task(desk.serve(port))
    try:
        state=await observe(active)
        assert state["transmit"] and not state["relay"] and state["identity"]==own_line
        assert peer.call in [s["station"] for s in state["trust"]["stations"]]
        mid=(await asyncio.to_thread(desk.operate,"send",{"to":peer.call,"text":"HF packet desk to independent station."}))["id"]
        print("Two-way station accepted the outgoing message.", flush=True)
        def delivered():
            return any(m["id"]==mid and m["state"]=="Delivered" and m["verified"] for m in desk.operate("status",{})["messages"])
        await observe(delivered,230)
        rows=await asyncio.to_thread(peer.messages,"in",mid)
        assert len(rows)==1 and rows[0]["text"]=="HF packet desk to independent station."
        print("HF Relay Messenger received an announcement with zero outgoing frames, retained trust and exchanged a signed message through its managed KISS gate.")
    finally:
        await stop(task)


if __name__=="__main__":
    assert {name for _,name in socket.if_nameindex()}=={"lo"}
    with tempfile.TemporaryDirectory() as root, contextlib.ExitStack() as clean:
        asyncio.run(run(Path(root),clean))
