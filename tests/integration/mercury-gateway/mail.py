"""Exchange one real B2F message through two native, acoustically coupled modems."""
import asyncio
import json
import os
import time

from mercury_gateway_chat import request


async def exchange(st, home, spawn, wait_for, modem):
    peer_home = home / "remote"
    def setup(base, call, port):
        config = base / ".config/pat/config.json"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps(dict(mycall=call, locator="FN31", version_reporting_disabled=True,
                          varahf=dict(addr=f"127.0.0.1:{port}", bandwidth=2300), auto_download_size_limit=65536)))
        mailbox = base / ".local/share/pat/mailbox"
        mailbox.mkdir(parents=True, exist_ok=True)
        return mailbox / call
    local = setup(home, "W1XYZ", 8300)
    remote = setup(peer_home, "K2ABC", 8400)
    # A previously received B2 message is Pat's own offline account check.
    archive = local / "archive"
    archive.mkdir(parents=True)
    (archive/"EXISTING.b2f").write_bytes(b"Mid: EXISTING\r\nFrom: K2ABC\r\nTo: W1XYZ\r\nSubject: Earlier\r\nBody: 4\r\n\r\ntest\r\n")
    attachment = home / "bench.bin"
    content = bytes([0,10,13,127,128,255]) * 18
    attachment.write_bytes(content)
    compose = await asyncio.create_subprocess_exec("pat","compose","--attachment",str(attachment),"--p2p-only","--subject","Acoustic transfer","--","K2ABC",
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL)
    await compose.communicate(b"The quick brown fox crosses the two-modem circuit.")
    assert compose.returncode == 0
    msg, = (local/"out").glob("*.b2f")
    peer = await spawn("pat", "--listen", "varahf", "http", "--addr", "127.0.0.1:18500",
                       env=dict(os.environ, HOME=str(peer_home)))
    async def peer_ready():
        for _ in range(45):
            if peer.returncode is not None:
                raise RuntimeError("Peer Pat exited")
            try:
                reader, writer = await asyncio.open_connection("127.0.0.1",18500)
                writer.close()
                await writer.wait_closed()
                return
            except ConnectionRefusedError:
                await asyncio.sleep(1)
        raise RuntimeError("Peer Pat server did not open")
    await peer_ready()
    await asyncio.sleep(2)
    def live(): return st.report()["live"]
    await wait_for(lambda: live().get("keyboard") and not live()["keyboard"]["unavailable"], time.monotonic()+75, "clear channel")
    before = modem()
    snap = live()
    await asyncio.to_thread(request, st, json.dumps(dict(action="mail-p2p",peer="K2ABC",visit=snap["visit"],
                            session=snap["keyboard"]["session"])).encode())
    await wait_for(lambda: (remote/"in"/msg.name).is_file(), time.monotonic()+190, "remote Pat inbox")
    await wait_for(lambda: (local/"sent"/msg.name).is_file(), time.monotonic()+90, "local Pat sent folder")
    received = (remote/"in"/msg.name).read_bytes()
    assert b"The quick brown fox" in received and content in received and b"bench.bin" in received
    await wait_for(lambda: live()["state"]=="Listening", time.monotonic()+90, "Mercury gateway listener")
    assert before and modem() == before and not msg.exists()
    await wait_for(lambda: st.report()["history"][0]["stats"].get("mail_success") is True, time.monotonic()+25, "Pat exchange receipt")
    history = st.report()["history"][0]
    assert history["stats"]["mail_sent"] == 1 and history["stats"]["mail_received"] == 0
    assert history["stats"]["direction"] == "outbound mail" and history["stats"]["rx_bytes"] > 0
    assert not live()["keyboard"]["lines"]
    print("Pat delivered the queued message to the peer inbox over two native Mercury modems. Gateway PID and listener recovered.")
