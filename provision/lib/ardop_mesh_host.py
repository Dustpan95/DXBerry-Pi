"""Local ARDOP FEC host for the upstream mesh application's length-prefixed records."""
import asyncio
import base64
from contextlib import suppress
import hashlib
import re

from mercury_gateway_host import rig

MAX_FRAME = 1024


def clear_frame(frame):
    return (16 <= len(frame) <= MAX_FRAME and frame[0] == 1 and frame[1] in (0, 1)
            and frame[2] & ~1 == 0 and 0 < frame[3] <= 32)


def envelope(frame):
    if not clear_frame(frame):
        raise ValueError("Unsupported mesh frame, flags or size.")
    digest = hashlib.sha256(frame).hexdigest()[:16].encode()
    return b"\nAMD1 " + digest + b" " + base64.b64encode(frame) + b"\n"


def unpack(line):
    fields = line.split()
    if len(fields) != 3 or fields[0] != b"AMD1" or len(fields[2]) > 1400:
        return None
    try:
        raw = base64.b64decode(fields[2], validate=True)
    except ValueError:
        return None
    if clear_frame(raw) and hashlib.sha256(raw).hexdigest()[:16].encode() == fields[1]:
        return raw
    return None


async def read_frame(reader, maximum):
    count = int.from_bytes(await reader.readexactly(2), "big")
    if not 1 <= count <= maximum:
        raise ValueError("Invalid frame size.")
    return await reader.readexactly(count)


async def run(profile, enabled, listener, modem, control):
    """The GUI owns this radio for the lifetime of the private, single-client bridge."""
    address = profile["rigctld"].rsplit(":",1)
    cat = profile["ptt"] == "cat" and enabled
    if cat and (len(address) != 2 or address[0] != "127.0.0.1" or not address[1].isdigit()):
        raise ValueError("A local CAT controller is required for this PTT profile.")
    destination = (address[0], int(address[1])) if cat else None
    reader, commands = await asyncio.open_connection("127.0.0.1",control)
    decoded, payloads = await asyncio.open_connection("127.0.0.1",modem)
    gui = None
    keyed = False
    owner = None
    permitted_until = 0
    ptt_deadline = 0
    loop = asyncio.get_running_loop()
    ready = asyncio.Event()
    radio_idle = asyncio.Event()
    buffered = asyncio.Event()
    channel_available = asyncio.Event()
    channel_available.set()
    clear_since = loop.time()
    error = loop.create_future()
    def command(line):
        commands.write(line.encode("ascii") + b"\r")
    async def release():
        nonlocal keyed
        if keyed:
            await asyncio.to_thread(rig,"T","0",address=destination)
            keyed = False
    async def watch():
        nonlocal keyed, ptt_deadline, clear_since
        while True:
            raw = await reader.readuntil(b"\r")
            line = raw.strip().decode("ascii","replace")
            if line.startswith("FAULT"):
                raise RuntimeError(line)
            if line == "BUSY TRUE":
                channel_available.clear()
            elif line == "BUSY FALSE":
                clear_since = loop.time()
                channel_available.set()
            if re.fullmatch(r"BUFFER [1-9][0-9]*",line):
                buffered.set()
            if line.upper() == ("FECID NOW TRUE" if enabled else "ENABLEPINGACK NOW FALSE"):
                ready.set()
            if line == "PTT TRUE" and cat:
                if loop.time() >= permitted_until:
                    raise ValueError("Unexpected modem key request.")
                # Set our release obligation before issuing the command.
                keyed = True
                ptt_deadline = loop.time()+45
                await asyncio.to_thread(rig,"T","1",address=destination)
            elif line == "PTT FALSE":
                await release()
            if line in ("NEWSTATE DISC","NEWSTATE FECRcv","NEWSTATE FECRecv"):
                radio_idle.set()
    async def watchdog():
        while True:
            await asyncio.sleep(.25)
            if keyed and loop.time() >= ptt_deadline:
                raise TimeoutError("The modem exceeded its PTT limit.")
    async def receive():
        pending = b""
        while True:
            frame = await read_frame(decoded,4096)
            if frame[:3] != b"FEC":
                continue
            parts = (pending + frame[3:]).split(b"\n")
            pending = parts.pop()
            if len(pending)>1500:
                pending=b""
            for line in parts:
                message=unpack(line)
                if gui and message:
                    gui.write(len(message).to_bytes(2,"big")+message)
                    await gui.drain()
    async def wait_clear():
        while True:
            await channel_available.wait()
            await asyncio.sleep(max(0, 2 - (loop.time()-clear_since)))
            if channel_available.is_set() and loop.time()-clear_since>=2:
                return

    async def client(rx,tx):
        nonlocal gui,owner,permitted_until
        if gui:
            tx.close()
            return
        gui=tx
        owner=asyncio.current_task()
        try:
            await asyncio.wait_for(ready.wait(),10)
            while True:
                message = await read_frame(rx,MAX_FRAME)
                if not enabled or not clear_frame(message):
                    continue
                wire = envelope(message)
                # Wait for both the previous burst and the modem’s busy-channel report.
                await asyncio.wait_for(radio_idle.wait(),120)
                radio_idle.clear()
                buffered.clear()
                payloads.write(len(wire).to_bytes(2,"big")+wire)
                await payloads.drain()
                await asyncio.wait_for(buffered.wait(),5)
                await asyncio.wait_for(wait_clear(),120)
                permitted_until=loop.time()+120
                command("FECSEND TRUE")
                await commands.drain()
        except asyncio.IncompleteReadError as exc:
            if exc.partial and not error.done(): error.set_exception(exc)
        except (OSError,ValueError,TimeoutError) as exc:
            if not error.done():
                error.set_exception(exc)
        finally:
            gui=None
            tx.close()
    tasks=[]
    try:
        tasks=[asyncio.create_task(f()) for f in (watch,watchdog,receive)]
        if enabled:
            for line in ("PROTOCOLMODE FEC","MYCALL "+profile["call"],"ENABLEPINGACK FALSE","FECMODE 4FSK.500.100","FECREPEATS 2","FECID TRUE"):
                command(line)
        else:
            for line in ("PROTOCOLMODE RXO","ENABLEPINGACK FALSE"):
                command(line)
        await commands.drain()
        radio_idle.set()
        async with await asyncio.start_server(client,"127.0.0.1",listener):
            finished,_=await asyncio.wait([*tasks,error],return_when=asyncio.FIRST_COMPLETED)
            for item in finished:
                item.result()
    finally:
        if owner:
            owner.cancel()
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        if enabled:
            with suppress(OSError):
                command("ABORT")
                await commands.drain()
        try:
            await release()
        finally:
            commands.close()
            payloads.close()


if __name__=="__main__":
    import json
    import signal
    import sys
    from pathlib import Path
    async def main():
        profile=json.loads(Path(sys.argv[1]).read_text())
        if not re.fullmatch(r"[A-Z0-9]{2,9}(-[0-9]{1,2})?",profile["call"]):
            raise ValueError("Configure the station callsign.")
        base=int(sys.argv[3])
        task=asyncio.create_task(run(profile,sys.argv[2]=="active",base+2,base+1,base))
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM,task.cancel)
        with suppress(asyncio.CancelledError): await task
    asyncio.run(main())
