"""Operator access to one native hm-net node through the radio's existing packet TNC."""
import asyncio
import collections
import contextlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HM = "/usr/lib/dxberry-hfrelay/hm"
RADIO = re.compile(r"[a-z][a-z0-9]{0,11}")
CALL = re.compile(r"(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*[0-9])[A-Z0-9]{2,6}(?:-(?:[1-9]|1[0-5]))?")
FEND = b"\xc0"


def atomic(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, path)


def read_json(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}


def address(raw):
    call = bytes(c >> 1 for c in raw[:6]).decode("ascii").rstrip()
    ssid = (raw[6] >> 1) & 15
    return f"{call}-{ssid}" if ssid else call


class AirGate:
    """KISS data only. No command frames, foreign source calls or transmit in monitor mode."""
    def __init__(self, call, enabled):
        self.call = call
        self.enabled = enabled
        self.used = collections.deque()

    def permits(self, escaped, now):
        if not self.enabled or not escaped.startswith(b"\x00"):
            return False
        frame = escaped[1:].replace(b"\xdb\xdc", FEND).replace(b"\xdb\xdd", b"\xdb")
        if not 17 <= len(frame) <= 330 or frame[14:16] != b"\x03\xf0" or not frame[13] & 1:
            return False
        if address(frame[:7]) != "HMNET" or address(frame[7:14]) != self.call:
            return False
        while self.used and self.used[0][0] <= now - 60:
            self.used.popleft()
        # Budget payload airtime plus preamble at the HF packet profile's 300 baud.
        cost = len(frame) + 22
        if sum(size for _, size in self.used) + cost > 900:
            return False
        self.used.append((now, cost))
        return True


class Desk:
    def __init__(self, radio):
        self.base = Path.home() / ".local/share/dxberry-hfrelay" / radio
        self.runtime = Path("/run") / ("dxberry-hfrelay-" + radio)
        self.settings = self.base / "access.json"

    def prepare(self, data):
        call = os.environ.get("HFRELAY_CALL", "").strip().upper()
        if not CALL.fullmatch(call):
            raise ValueError("Set the station callsign before starting the HF relay.")
        if set(data) != {"transmit", "relay"} or not all(type(v) is bool for v in data.values()):
            raise ValueError("Choose receive monitoring or two-way messaging.")
        if data["relay"] and not data["transmit"]:
            raise ValueError("Forwarding needs two-way operation.")
        if data["transmit"] and os.getenv("HFRELAY_CAN_TX") != "true":
            raise ValueError("Two-way operation requires Full wiring and a working transmit profile.")
        directory = self.base / call
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        config = directory / "station.toml"
        if not config.exists():
            atomic(config, '[station]\nkey = "station.key"\n[radio]\nbeacon_minutes = 0\n')
        if not (directory / "station.key").exists():
            subprocess.run([HM, "--config", str(config), "keygen", "--call", call],
                           check=True, stdout=subprocess.DEVNULL, timeout=10)
        atomic(self.settings, json.dumps(dict(call=call, **data)))

    def profile(self):
        cfg = read_json(self.settings)
        if not CALL.fullmatch(cfg.get("call", "")):
            raise ValueError("Start the HF relay to initialize the station identity.")
        return cfg, self.base / cfg["call"]

    def api(self, path, data=None):
        _, directory = self.profile()
        port = int((self.runtime / "port").read_text())
        token = (directory / "station.token").read_text().strip()
        url = f"http://127.0.0.1:{port}/api/{path}"
        request = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                         headers={"Authorization": "Bearer " + token, "Content-Type":"application/json"})
        try:
            with urllib.request.urlopen(request, timeout=2.5) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            raise ValueError(f"Relay declined the request (HTTP {error.code}).") from error

    def operate(self, action, data):
        if action == "status":
            cfg = read_json(self.settings)
            out = dict(running=False, owner=os.getenv("HFRELAY_OWNER", ""), call=cfg.get("call"),
                       transmit=False, relay=False, active=os.getenv("HFRELAY_ACTIVE")=="true",
                       packet_running=os.getenv("HFRELAY_PACKET_RUNNING")=="true")
            if out["owner"] == "hfpacket" and (self.runtime / "port").exists():
                try:
                    st = self.api("status")
                except (OSError, ValueError):
                    return out
                if st["call"] != cfg["call"] or st["internet_peers"] or st["internet_listen"] or st["modem"]:
                    raise ValueError("Unexpected relay identity or network transport.")
                out.update(running=True, connected=bool(st["radio"]), transmit=cfg["transmit"], relay=cfg["relay"],
                           identity=st["trust_line"], heard=st["heard"][:64], messages=self.api("messages?direction=all&limit=32"),
                           trust=self.api("trust"))
            return out
        cfg, _ = self.profile()
        if action == "trust":
            if not isinstance(data.get("identity"), str):
                raise ValueError("Enter the other station’s public identity.")
            line = data["identity"].strip().split()
            if len(line) != 2 or not CALL.fullmatch(line[0]) or not re.fullmatch("[0-9a-fA-F]{64}", line[1]):
                raise ValueError("Paste a callsign and its 64-digit public key.")
            if line[0] == cfg["call"]:
                raise ValueError("Use the other station's identity.")
            return self.api("trust", {"line":" ".join(line)})
        if action == "send":
            if not all(isinstance(data.get(k), str) for k in ("to","text")):
                raise ValueError("Enter the station and message.")
            dest = data["to"].strip().upper()
            text = data["text"].strip()
            if not cfg["transmit"] or not CALL.fullmatch(dest) or dest == cfg["call"] or not 1 <= len(text.encode()) <= 2048:
                raise ValueError("Enable two-way messaging and enter another station and 1–2048 bytes of text.")
            return self.api("send", {"to":dest,"text":text})
        raise ValueError("Unknown relay operation.")

    async def serve(self, tnc_port=8311):
        cfg, directory = self.profile()
        gate = AirGate(cfg["call"], cfg["transmit"])
        # Keep this exact socket for the life of the node. A replacement TNC requires a new start.
        air_in, air_out = await asyncio.open_connection("127.0.0.1", tnc_port)
        loop = asyncio.get_running_loop()
        ended = loop.create_future()
        active = False

        async def attach(rx, tx):
            nonlocal active
            if active:
                tx.close()
                return
            active = True

            async def receive():
                while chunk := await air_in.read(8192):
                    tx.write(chunk)
                    await tx.drain()

            async def transmit():
                fragment = b""
                while chunk := await rx.read(4096):
                    frames = (fragment + chunk).split(FEND)
                    fragment = frames.pop()
                    if len(fragment) > 1024:
                        raise ValueError("Invalid packet framing.")
                    for frame in frames:
                        if gate.permits(frame, time.monotonic()):
                            air_out.write(FEND + frame + FEND)
                            await air_out.drain()
            tasks = [asyncio.create_task(receive()), asyncio.create_task(transmit())]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                tx.close()
                if not ended.done():
                    ended.set_result(True)

        server = await asyncio.start_server(attach, "127.0.0.1", 0)
        kiss = server.sockets[0].getsockname()[1]
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            http = sock.getsockname()[1]
        relay = str(bool(cfg["relay"] and cfg["transmit"])).lower()
        args = [HM, "--config", str(directory / "station.toml"), "node", "--no-internet",
                "--kiss", f"127.0.0.1:{kiss}", "--http", f"127.0.0.1:{http}", "--bitrate", "300",
                "--modem", "false", "--beacon-minutes", "0", "--relay", relay, "--mailbox", relay]
        # hm prints its private web token at startup. Only the authenticated station GUI needs it.
        child = await asyncio.create_subprocess_exec(*args, cwd=directory, stdout=subprocess.DEVNULL,
                                                     stderr=subprocess.DEVNULL)
        child_wait = asyncio.create_task(child.wait())
        try:
            atomic(self.runtime / "port", str(http))
            await asyncio.wait([ended, child_wait], return_when=asyncio.FIRST_COMPLETED)
            raise RuntimeError("HF packet connection or relay process closed. Check the modem and start again.")
        finally:
            # Close both transports before waiting for accepted clients on Python 3.13.
            server.close()
            (self.runtime / "port").unlink(missing_ok=True)
            air_out.close()
            if child.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    child.terminate()
            try:
                await asyncio.wait_for(asyncio.shield(child_wait), timeout=3)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    child.kill()
                await child_wait
            await server.wait_closed()


def main():
    action, radio = sys.argv[1:]
    if not RADIO.fullmatch(radio):
        raise ValueError("Invalid radio name.")
    os.umask(0o077)
    desk = Desk(radio)
    if action == "serve":
        asyncio.run(desk.serve())
    else:
        data = {} if action == "status" else json.loads(sys.stdin.buffer.read(8193))
        if not isinstance(data, dict):
            raise ValueError("Invalid relay request.")
        if action == "prepare":
            desk.prepare(data)
        else:
            print(json.dumps(desk.operate(action, data)))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as err:
        sys.exit(str(err))
