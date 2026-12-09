"""An operator's keyboard session on the running gateway's home service channel."""
import asyncio
from collections import deque
import json
import os
import re
import secrets
import socket
import time

from mercury_gateway import CALL, in_schedule
from mercury_gateway_mail import MailExchange


def request(station, raw):
    if os.getenv("GW_OWNER") != "mercurygw" or os.getenv("GW_PTT") != "true":
        raise ValueError("Assign this radio to Mercury HF Gateway with managed PTT first.")
    if len(raw) > 2048:
        raise ValueError("Keyboard request is too large.")
    payload = json.dumps(json.loads(raw)).encode() + b"\n"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(24)
        conn.connect(str(station.runtime / "keyboard.sock"))
        conn.sendall(payload)
        with conn.makefile("rb") as response:
            result = json.loads(response.readline(4096))
    if "error" in result:
        raise ValueError(result["error"])
    return result


class Keyboard:
    def __init__(self, host):
        self.host = host
        self.active = False
        self.session = ""
        self.lines = deque(maxlen=60)
        self.partial = bytearray()
        self.notice = ""
        self.requests = asyncio.Lock()
        self.sent_ids = set()

    def calling(self):
        return self.active and not self.host.stats.get("connected")

    def inbound(self):
        self.session = secrets.token_hex(12)
        self.notice = self.host.peer + " connected to the bulletin board."
        self.lines.clear()
        self.sent_ids.clear()
        self.partial.clear()

    def unavailable(self, ignore_file=False):
        h = self.host
        if h.carousel and not ignore_file:
            return "The station is broadcasting a file."
        if h.away or h.target or h.ack:
            return "Waiting for the gateway to return to its home dial."
        if not h.c["answer"]:
            return "Enable addressed calls in the operating profile to use the keyboard."
        if reason := h.blocked():
            return reason
        if h.state != "Listening" or h.channel_busy is not False:
            return "Waiting for a clear-channel report from the modem."
        return None

    def view(self):
        return dict(session=self.session, active=self.active, stopping=self.host.stopping,
                    note=self.notice, lines=list(self.lines),
                    unavailable=self.unavailable())

    def receive(self, chunk):
        for byte in chunk:
            if byte in (10, 13):
                self.flush()
            else:
                self.partial.append(byte)
                if len(self.partial) >= 512:
                    self.flush()

    def flush(self):
        if self.partial:
            line = self.partial.decode("utf-8", "replace")
            if self.active and self.host.direct.line(line):
                self.partial.clear()
                return
            self.lines.append(("rx", "".join(c if c.isprintable() else " " for c in line)))
            self.partial.clear()

    def ended(self, reason):
        if self.active or self.host.contact:
            self.flush()
            self.active = False
            self.notice = reason
            self.session = secrets.token_hex(12)

    async def handle(self, data):
        from mercury_gateway_host import dial_ok, rig
        h = self.host
        if not isinstance(data, dict) or data.get("visit") != h.visit or data.get("session") != self.session:
            raise ValueError("The radio session changed. Refresh before trying again.")
        action = data.get("action")
        if action == "end" and self.active:
            h.hangup()
            self.notice = "Disconnect requested."
        elif not h.ready or not in_schedule(h.profile) or h.station.read() != h.profile:
            raise ValueError("The operating profile or schedule changed.")
        elif action == "join" and h.contact and not h.stopping and not self.active and h.stats.get("direction") == "inbound":
            self.active = True
            h.pending.clear()
            self.partial.clear()
            self.notice = "Keyboard connected to " + h.peer
            h.state = "Keyboard connected"
            h.reply("Station operator joined the keyboard.")
        elif action == "file-send":
            h.direct.offer(data.get("file"))
        elif action == "file-broadcast":
            h.start_file(data.get("file"),data.get("seconds"))
        elif action == "file-stop" and h.carousel:
            h.stop_file("Stopped by operator. An in-flight frame may finish.")
        elif action in ("call", "mail-rms", "mail-p2p"):
            peer = data.get("peer")
            if not isinstance(peer, str) or not CALL.fullmatch(peer) or len(peer) > 9 or peer == h.c["callsign"]:
                raise ValueError("Enter the other station’s callsign.")
            if reason := self.unavailable():
                raise ValueError(reason)
            activity = h.activity
            exchange = None
            if action != "call":
                exchange = MailExchange(h, peer, action == "mail-p2p")
                await exchange.prepare()
            try:
                if (not await asyncio.to_thread(dial_ok, h.c) or await asyncio.to_thread(rig, "t") != ["0"]
                        or h.activity != activity or self.unavailable() or not in_schedule(h.profile)
                        or h.station.read() != h.profile or (exchange and (not exchange.control or not exchange.data))):
                    raise ValueError("The radio or channel changed before the call.")
            except BaseException:
                if exchange:
                    await exchange.close()
                raise
            h.mail = exchange
            h.peer, h.started = peer, time.monotonic()
            h.stats = dict(direction=("outbound mail" if exchange else "outbound chat"), connected=False, rx_bytes=0, tx_bytes=0,
                           link_bandwidth=h.c["bandwidth"], version=h.version)
            h.begin_contact("Calling")
            if exchange:
                exchange.contact = h.contact
            self.active = True
            self.session = secrets.token_hex(12)
            self.lines.clear()
            self.sent_ids.clear()
            self.partial.clear()
            self.notice = "Calling " + peer
            h.state = "Calling " + peer
            h.control.write(f"CONNECT {h.c['callsign']} {peer}\r".encode("ascii"))
        elif action == "send" and not h.mail and self.active and h.stats.get("connected") and not h.stopping:
            body = data.get("body")
            if not isinstance(body, str) or not re.fullmatch(r"[ -~]{1,195}", body) or not body.strip():
                raise ValueError("Enter up to 195 printable characters on one line.")
            ident = data.get("id")
            if not isinstance(ident, str) or not re.fullmatch("[0-9a-f]{32}", ident):
                raise ValueError("Invalid message identifier.")
            if ident in self.sent_ids:
                return {"ok": True}
            if h.stats["tx_bytes"] + len(body) + 1 > 8192:
                raise ValueError("This contact reached its text limit.")
            payload = (body + "\n").encode("ascii")
            h.data.write(payload)
            h.stats["tx_bytes"] += len(payload)
            self.sent_ids.add(ident)
            self.lines.append(("tx", body))
            self.notice = "Message submitted to the modem."
        else:
            raise ValueError("This action is unavailable for the current contact.")
        h.publish(True)
        return {"ok": True}

    async def serve(self):
        path = self.host.station.runtime / "keyboard.sock"
        path.unlink(missing_ok=True)
        tasks = set()

        async def client(reader, writer):
            task = asyncio.current_task()
            tasks.add(task)
            result = {"error": "Keyboard request failed."}
            try:
                data = json.loads(await asyncio.wait_for(reader.readuntil(b"\n"), 3))
                async with self.requests:
                    result = await self.handle(data)
            except (ValueError, OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as error:
                result = {"error": str(error) or "Keyboard request timed out."}
            finally:
                try:
                    writer.write(json.dumps(result).encode() + b"\n")
                    await writer.drain()
                except OSError:
                    pass
                writer.close()
                tasks.discard(task)

        server = await asyncio.start_unix_server(client, path, limit=2048)
        try:
            os.chmod(path, 0o600)
            async with server:
                await server.serve_forever()
        finally:
            path.unlink(missing_ok=True)
            pending = list(tasks)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
