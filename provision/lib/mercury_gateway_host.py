"""Inbound-only station host for Mercury's CR-delimited control and raw data sockets."""
import asyncio
import contextlib
import json
import os
import re
import signal
import socket
import subprocess
import time

from mercury_gateway import CALL, GRID, atomic, in_schedule, supports_beacon, validate

MODULATION = {1: "DATAC1", 3: "DATAC3", 4: "DATAC4", 15: "DATAC15", 16: "DATAC16",
              17: "DATAC17", 25: "QAM16C2", 26: "DATAC17W", 27: "QAM16C2W", 28: "DATAN1",
              29: "QAM16N1", 30: "QAM16N2", 100: "MFSK", 103: "MFSK500", 104: "MFSK2K", 110: "PSK3"}
PORT = 8300  # Inside the service's private network namespace.
CAT = "127.0.0.1:4532"


class RadioOffline(ConnectionError):
    """The assigned CAT service stopped answering; its VFO may reset on reconnect."""


def rig(*commands, address=("127.0.0.1", 4532)):
    # Speak to the already-owned rigctld directly. A second Hamlib client
    # handle may apply its own local PTT type instead of querying the server.
    expected = {"t": 1, "f": 1, "m": 2, "s": 2, "T": 1, "M": 1, "F": 1}[commands[0]]
    lines = []
    try:
        with socket.create_connection(address, timeout=2) as sock, sock.makefile("rb") as rd:
            sock.sendall((" ".join(commands) + "\n").encode("ascii"))
            for _ in range(expected):
                raw = rd.readline(256)
                if not raw.endswith(b"\n"):
                    raise RadioOffline("Incomplete response from the radio.")
                line = raw.decode("ascii").strip()
                if line.startswith("RPRT") and line != "RPRT 0":
                    raise ValueError(f"CAT {commands[0]} failed ({line}).")
                lines.append(line)
    except OSError as error:
        raise RadioOffline("Waiting for the assigned CAT service.") from error
    if commands[0].isupper() and lines != ["RPRT 0"]:
        raise ValueError("Radio did not confirm the CAT write.")
    return lines


def dial_ok(c, address=("127.0.0.1", 4532)):
    freq = rig("f", address=address)
    mode = rig("m", address=address)
    if not freq or not mode or int(float(freq[0])) != c["frequency"] or mode[0] != c["mode"]:
        return False
    if c["answer"]:
        split = rig("s", address=address)
        if not split or split[0] != "0":
            raise ValueError("A confirmed simplex VFO is required for automatic replies.")
    return True


def tune(c):
    if not c["answer"] and dial_ok(c):
        return
    ptt = rig("t")
    if ptt != ["0"]:
        raise ValueError(f"Waiting for an idle radio before tuning (PTT {ptt[0]}).")
    if not dial_ok(c):
        rig("M", c["mode"], "0")
        rig("F", str(c["frequency"]))
    if not dial_ok(c):
        raise ValueError("The radio did not confirm the configured dial and sideband.")


def check_audio(c, env):
    for kind, key in (("sources", "PULSE_SOURCE"), ("sinks", "PULSE_SINK")):
        if kind == "sinks" and not c["answer"]:
            continue
        result = subprocess.run(["pactl", "list", "short", kind], env=env, capture_output=True,
                                timeout=2, text=True)
        if result.returncode or not any(line.split()[1:2] == [env[key]] for line in result.stdout.splitlines()):
            raise ValueError("Waiting for the registered radio audio " + kind + ".")


def ini(c):
    # Every key comes from the gateway profile. No interactive Mercury keys or
    # station encryption keys are read. The modem's own beacon is the only timer.
    ptt = "hamlib" if c["answer"] else "none"
    enabled = str(c["beacon"]).lower()
    return f"""[main]
callsign = {c['callsign']}
sound_system = pulse
input_device = default
output_device = default
arq_tcp_base_port = {PORT}
ui_enabled = false
waterfall_enabled = false
verbose = true
[ptt]
method = {ptt}
hamlib_model = 2
device = {CAT}
[crypto]
mode = off
[store]
enabled = false
[channel]
busy_detect = true
[arq]
max_keydown_s = 45
[tnc]
keepalive_s = 10
[beacon]
enable = {enabled}
interval_s = {c['interval']}
grid = {c['grid']}
frequency_hz = {c['frequency']}
"""


class Host:
    def __init__(self, station, c):
        self.station, self.c = station, c
        self.peer = self.contact = None
        self.ready = False
        self.control = self.data = None
        self.commands = self.reply_bytes = 0
        self.pending = bytearray()
        self.started = self.keyed = None
        self.last_control = time.monotonic()
        self.state = "Starting modem"
        self.stats = {}
        self.channel_busy = None
        self.last_saved = 0
        self.stopping = False

    def publish(self, force=False):
        if not force and time.monotonic() - self.last_saved < 2:
            return
        self.last_saved = time.monotonic()
        atomic(self.station.live, dict(state=self.state, peer=self.peer, busy=self.channel_busy,
               updated=int(time.time()), stats=self.stats, keyed=self.keyed is not None))

    def finish(self, reason):
        if self.contact:
            with self.station.database() as db:
                db.execute("UPDATE contacts SET end=?,result=?,stats=? WHERE id=?",
                           (int(time.time()), reason, json.dumps(self.stats), self.contact))
        self.contact = self.peer = self.started = None
        self.pending.clear()
        self.commands = self.reply_bytes = 0
        self.stopping = False

    def heard(self, call, freq, grid, bw, snr):
        if not CALL.fullmatch(call) or not 0 < freq < 100000000000 or bw not in (500, 2300, 2750):
            return
        with self.station.database() as db:
            db.execute("""INSERT INTO heard VALUES(?,?,?,?,?,?) ON CONFLICT(call,frequency)
                 DO UPDATE SET grid=CASE WHEN excluded.grid='' THEN heard.grid ELSE excluded.grid END,
                 bw=excluded.bw,snr=coalesce(excluded.snr,heard.snr),seen=excluded.seen""",
                       (call, freq, grid, bw, snr, int(time.time())))
            db.execute("DELETE FROM heard WHERE rowid NOT IN (SELECT rowid FROM heard ORDER BY seen DESC LIMIT 200)")

    def on_control(self, line):
        self.last_control = time.monotonic()
        parts = line.split()
        if not parts:
            return
        cmd = parts[0]
        if cmd == "CONNECTED" and len(parts) == 4:
            peer, dest, bw = parts[1:]
            if not self.ready or not self.c["answer"] or dest != self.c["callsign"] or not CALL.fullmatch(peer) or bw not in ("500", "2300", "2750"):
                raise ValueError("Unexpected ARQ connection. Modem stopped.")
            self.finish("Replaced")
            self.peer = peer
            self.started = time.monotonic()
            self.stats = dict(rx_bytes=0, tx_bytes=0, disconnect_retries=0, repeat_requests=0)
            with self.station.database() as db:
                self.contact = db.execute("INSERT INTO contacts(start,peer,frequency,bandwidth,result) VALUES(?,?,?,?,?)",
                        (int(time.time()), peer, self.c["frequency"], int(bw), "In progress")).lastrowid
                db.execute("DELETE FROM contacts WHERE id NOT IN (SELECT id FROM contacts ORDER BY id DESC LIMIT 200)")
            self.state = "Connected"
            self.reply(self.c["callsign"] + " Mercury gateway. Type HELP.")
        elif cmd == "DISCONNECTED":
            self.finish("Disconnected")
            self.state = "Listening" if self.c["answer"] else "Monitoring"
        elif line in ("BUSY ON", "BUSY OFF"):
            self.channel_busy = line.endswith("ON")
        elif line == "PTT ON":
            if not self.c["answer"]:
                raise ValueError("Unexpected modem PTT request in monitor mode.")
            if self.keyed is None:
                self.keyed = time.monotonic()
        elif line == "PTT OFF":
            self.keyed = None
        elif cmd == "SN" and re.fullmatch(r"SN -?\d{1,3}(?:\.\d+)?", line):
            self.stats["snr"] = float(parts[1])
        elif m := re.fullmatch(r"BITRATE \((\d{1,4})\) (\d{1,8}) BPS", line):
            code, rate = map(int, m.groups())
            self.stats.update(bps=rate, modulation=MODULATION.get(code, f"Code {code}"))
        elif cmd == "BUFFER" and len(parts) == 2 and re.fullmatch(r"\d{1,10}", parts[1]):
            self.stats["queued_bytes"] = int(parts[1])
        elif cmd == "CQFRAME" and len(parts) == 3 and parts[2].isdigit():
            self.heard(parts[1], self.c["frequency"], "", int(parts[2]), None)
        elif cmd == "MONITOR" and len(parts) >= 4 and parts[2] in ("CQ", "STATION"):
            fields = dict(s.split("=", 1) for s in parts[3:] if "=" in s)
            freq = fields.get("FREQ", str(self.c["frequency"]))
            grid = fields.get("GRID", "")
            snr, bw = fields.get("SNR", ""), fields.get("BW", "")
            if (freq.isdigit() and bw.isdigit() and (not grid or GRID.fullmatch(grid))
                    and re.fullmatch(r"-?\d{1,3}(?:\.\d+)?", snr)):
                self.heard(fields.get("CALL", fields.get("FROM", "")), int(freq), grid, int(bw), float(snr))
        self.publish()

    def hangup(self):
        if self.peer and not self.stopping:
            self.stopping = True
            self.control.write(b"DISCONNECT\r")

    def reply(self, message):
        if not self.peer or self.stopping:
            return
        payload = (message.replace("\n", "\r") + "\r").encode("ascii")
        self.reply_bytes += len(payload)
        if self.reply_bytes > 8192:
            self.hangup()
            return
        self.data.write(payload)
        self.stats["tx_bytes"] += len(payload)

    def on_data(self, chunk):
        if not self.peer or self.stopping:
            return
        self.stats["rx_bytes"] += len(chunk)
        for byte in chunk:
            if byte in (10, 13):
                if self.pending:
                    line = self.pending.decode("ascii")
                    self.pending.clear()
                    self.command(line)
                    if self.stopping:
                        break
            elif 32 <= byte < 127 and len(self.pending) < 200:
                self.pending.append(byte)
            else:
                self.hangup()
                return

    def command(self, line):
        self.commands += 1
        if self.commands > 32 or line.upper() in ("BYE", "QUIT"):
            self.hangup()
            return
        cmd, _, arg = line.strip().partition(" ")
        cmd = cmd.upper()
        if cmd == "INFO":
            self.reply(self.c["bulletin"] or self.c["callsign"] + " " + self.c["grid"])
        elif cmd == "LIST":
            with self.station.database() as db:
                rows = db.execute("SELECT id,call FROM posts ORDER BY id DESC LIMIT 10").fetchall()
            self.reply("\n".join(f"{r['id']} {r['call']}" for r in rows) or "No public messages.")
        elif cmd == "READ" and re.fullmatch(r"[0-9]{1,12}", arg):
            with self.station.database() as db:
                row = db.execute("SELECT call,body FROM posts WHERE id=?", (int(arg),)).fetchone()
            self.reply(f"{row['call']}: {row['body']}" if row else "Message unavailable.")
        elif cmd == "POST" and self.c["posts"] and arg.strip():
            with self.station.database() as db:
                row = db.execute("INSERT INTO posts(ts,call,body) VALUES(?,?,?)",
                                 (int(time.time()), self.peer, arg.strip()))
                db.execute("DELETE FROM posts WHERE id NOT IN (SELECT id FROM posts ORDER BY id DESC LIMIT 100)")
                self.reply(f"Saved public message {row.lastrowid}.")
        else:
            self.reply("INFO / LIST / READ number / " + ("POST public text / " if self.c["posts"] else "") + "BYE")

    async def startup(self, rd):
        cmds = ["LISTEN OFF", "MYCALL " + self.c["callsign"], "BW" + str(self.c["bandwidth"]),
                "BUSYDETECT ON", "MONITOR ON" if self.c["monitor"] else "MONITOR OFF"]
        if self.c["answer"]:
            cmds.append("LISTEN ON")
        for cmd in cmds:
            self.control.write(cmd.encode("ascii") + b"\r")
            await self.control.drain()
            while True:
                line = (await rd.readuntil(b"\r")).decode("ascii", "replace").strip()
                if line == "OK":
                    break
                if line in ("WRONG", "BUSY"):
                    raise ValueError("Modem rejected " + cmd.split()[0])
                self.on_control(line)
        self.ready = True
        self.state = "Listening" if self.c["answer"] else "Monitoring"
        self.publish(True)

    async def controls(self, reader):
        while True:
            raw = await reader.readuntil(b"\r")
            self.on_control(raw.decode("ascii", "replace").strip())

    async def payloads(self, reader):
        while True:
            chunk = await reader.read(1024)
            if not chunk:
                raise ConnectionError("Modem data socket closed.")
            self.on_data(chunk)
            await self.data.drain()

    async def diagnostics(self, reader):
        while line := await reader.readline():
            if not self.contact:
                continue
            if b"Disconnect tx retry=" in line:
                self.stats["disconnect_retries"] += 1
            elif re.search(rb"rx round lv=\d+ unheard: asking again", line):
                self.stats["repeat_requests"] += 1

    async def guard(self, env):
        next_probe = next_ping = 0
        while True:
            await asyncio.sleep(1)
            if self.station.read() != self.c or not in_schedule(self.c):
                return
            if time.monotonic() >= next_ping:
                self.control.write(b"BUFFER\r")
                await self.control.drain()
                next_ping = time.monotonic() + 10
            if time.monotonic() - self.last_control > 45:
                raise ValueError("Modem control heartbeat expired.")
            if self.keyed is not None and time.monotonic() - self.keyed > 75:
                raise ValueError("Transmit watchdog expired.")
            if self.started and time.monotonic() - self.started > 900:
                self.hangup()
                if time.monotonic() - self.started > 940:
                    raise ValueError("ARQ session time limit expired.")
            if time.monotonic() >= next_probe:
                await asyncio.to_thread(check_audio, self.c, env)
                if not await asyncio.to_thread(dial_ok, self.c):
                    raise ValueError("Dial or mode changed. Waiting for the configured channel.")
                next_probe = time.monotonic() + 3
            self.publish()

    async def run(self, env):
        cfg = self.station.runtime / "gateway.ini"
        cfg.write_text(ini(self.c))
        proc = await asyncio.create_subprocess_exec("mercury", "-C", str(cfg), "-v", env=env,
                 cwd=self.station.runtime, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                 stderr=asyncio.subprocess.STDOUT)
        tasks = [asyncio.create_task(self.diagnostics(proc.stdout)), asyncio.create_task(proc.wait())]
        try:
            for _ in range(60):
                if proc.returncode is not None:
                    raise ValueError("Mercury exited during startup.")
                try:
                    rd, self.control = await asyncio.open_connection("127.0.0.1", PORT, limit=8192)
                    break
                except ConnectionRefusedError:
                    await asyncio.sleep(.25)
            else:
                raise ValueError("Mercury did not open its control socket.")
            data, self.data = await asyncio.open_connection("127.0.0.1", PORT + 1)
            await asyncio.wait_for(self.startup(rd), 15)
            tasks.extend(asyncio.create_task(coro) for coro in (self.controls(rd), self.payloads(data), self.guard(env)))
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
            if tasks[-1] not in done:
                raise ConnectionError("Mercury stopped or disconnected.")
        finally:
            for task in tasks:
                task.cancel()
            if proc.returncode is None:
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), 3)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
            for writer in (self.control, self.data):
                if writer:
                    writer.close()
            await asyncio.gather(*tasks, return_exceptions=True)
            if self.c["answer"]:
                with contextlib.suppress(OSError, ValueError, subprocess.SubprocessError):
                    await asyncio.to_thread(rig, "T", "0")
            self.finish("Modem stopped")


async def supervise(station):
    # The session's UNIX socket ends at its own rigctld. This TCP listener is
    # visible only inside the companion's private network namespace.
    env = dict(os.environ, PULSE_SERVER="unix:/run/dxberry/audio/" + station.radio + "/native",
               PULSE_SOURCE=station.radio.upper() + ".in", PULSE_SINK=station.radio.upper(),
               XDG_RUNTIME_DIR=str(station.runtime), XDG_CONFIG_HOME=str(station.runtime / "config"),
               XDG_DATA_HOME=str(station.runtime / "data"), HOME=str(station.runtime))
    proxy = await asyncio.create_subprocess_exec("socat", "TCP4-LISTEN:4532,bind=127.0.0.1,reuseaddr,fork",
               "UNIX-CONNECT:" + str(station.runtime / "cat"))
    previous = None
    tuned = False
    capable = supports_beacon()
    with station.database() as db:
        db.execute("UPDATE contacts SET end=?, result='Station restarted' WHERE end IS NULL", (int(time.time()),))
    try:
        while True:
            if proxy.returncode is not None:
                raise OSError("Private CAT relay exited.")
            try:
                c = validate(station.read(), capable, os.getenv("GW_PTT") == "true")
                if previous != c or not in_schedule(c):
                    tuned = False
                previous = c
                if not in_schedule(c):
                    message = "Outside operating schedule"
                elif not (station.runtime / "cat").exists():
                    message = "Waiting for the radio session"
                else:
                    await asyncio.to_thread(check_audio, c, env)
                    if not tuned:
                        await asyncio.to_thread(tune, c)
                        tuned = True
                    if not await asyncio.to_thread(dial_ok, c):
                        raise ValueError("Waiting for the configured dial and mode.")
                    host = Host(station, c)
                    await host.run(env)
                    continue
            except RadioOffline as error:
                tuned = False
                message = str(error)
            except (ValueError, OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, subprocess.SubprocessError) as error:
                message = str(error) or "Modem timed out."
            atomic(station.live, {"state": message, "updated": int(time.time())})
            await asyncio.sleep(4)
    finally:
        if proxy.returncode is None:
            proxy.terminate()
            await proxy.wait()


def serve(station):
    if os.getenv("APP") != "mercurygw" or os.getenv("RADIO") != station.radio:
        raise ValueError("The gateway must start through its assigned radio session.")
    if {name for _, name in socket.if_nameindex()} != {"lo"}:
        raise ValueError("A private modem network is required.")
    async def service():
        task = asyncio.create_task(supervise(station))
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
        with contextlib.suppress(asyncio.CancelledError):
            await task
    asyncio.run(service())
