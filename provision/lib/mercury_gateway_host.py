"""Station host for Mercury's CR-delimited control and raw data sockets."""
import asyncio
import contextlib
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import time

from mercury_gateway_chat import Keyboard
import mercury_gateway_discovery as discovery
import mercury_gateway_detector as detector
import mercury_gateway_spectrum as spectrum
import mercury_gateway_files as files
from mercury_gateway import CALL, GRID, atomic, in_schedule, supports_beacon, validate

MODULATION = {1: "DATAC1", 3: "DATAC3", 4: "DATAC4", 15: "DATAC15", 16: "DATAC16",
              17: "DATAC17", 25: "QAM16C2", 26: "DATAC17W", 27: "QAM16C2W", 28: "DATAN1",
              29: "QAM16N1", 30: "QAM16N2", 100: "MFSK", 103: "MFSK500", 104: "MFSK2K", 110: "PSK3"}
CALL_TIMEOUT = 60
PORT = 8300  # Inside the service's private network namespace.
CAT = "127.0.0.1:4532"


class RadioOffline(ConnectionError):
    """The assigned CAT service stopped answering; its VFO may reset on reconnect."""


class DialMismatch(ValueError):
    """Wait for a matching readback or a revised profile before writing again."""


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
                if line == "RPRT -20":
                    raise RadioOffline("Radio reports power off. Waiting for it to power on.")
                if line in ("RPRT -5", "RPRT -6"):  # Hamlib timeout or I/O error
                    raise RadioOffline("Waiting for the assigned radio to answer CAT.")
                if line.startswith("RPRT") and line != "RPRT 0":
                    raise ValueError(f"CAT {commands[0]} failed ({line}).")
                lines.append(line)
    except OSError as error:
        raise RadioOffline("Waiting for the assigned CAT service.") from error
    if commands[0].isupper() and lines != ["RPRT 0"]:
        raise ValueError("Radio did not confirm the CAT write.")
    return lines


def read_dial(address=("127.0.0.1", 4532)):
    freq = int(float(rig("f", address=address)[0]))
    mode, width = rig("m", address=address)
    return freq, mode, int(width) if width.isdigit() and int(width) > 0 else None


def dial_problem(c, address=("127.0.0.1", 4532), reading=None, check_filter=False):
    freq, mode, width = reading or read_dial(address)
    differences = []
    if freq != c["frequency"]:
        differences.append(f"Dial requested {c['frequency']:,} Hz, radio reports {freq:,} Hz. Check the frequency units.")
    if mode != c["mode"]:
        differences.append(f"Mode requested {c['mode']}, radio reports {mode}. Choose a supported upper-sideband mode.")
    if check_filter and c["rx_filter_hz"] and width != c["rx_filter_hz"]:
        actual = f"{width} Hz" if width else "no width"
        differences.append(f"Receive filter requested {c['rx_filter_hz']} Hz, radio reports {actual}. Choose a supported width or leave it blank.")
    if differences:
        return " ".join(differences)
    if c["answer"]:
        split = rig("s", address=address)
        if not split or split[0] != "0":
            raise ValueError("A confirmed simplex VFO is required for automatic replies.")
    return None


def dial_ok(c, address=("127.0.0.1", 4532)):
    return dial_problem(c, address) is None


def require_dial(c):
    reading = read_dial()
    problem = dial_problem(c, reading=reading, check_filter=True)
    if problem:
        raise DialMismatch(problem)
    return reading[2]


def require_idle():
    ptt = rig("t")
    if ptt != ["0"]:
        raise ValueError(f"Waiting for an idle radio (PTT {ptt[0]}).")


def tune(c):
    if (c["scan"] or c["probes"]) and rig("s")[:1] != ["0"]:
        raise ValueError("Discovery requires a confirmed simplex VFO before tuning.")
    if not c["answer"] and dial_problem(c, check_filter=True) is None:
        return
    require_idle()
    if c["answer"] and rig("s")[:1] != ["0"]:
        raise ValueError("A confirmed simplex VFO is required before tuning for automatic replies.")
    freq, mode, width = read_dial()
    filter_change = c["rx_filter_hz"] and width != c["rx_filter_hz"]
    if (freq, mode) == (c["frequency"], c["mode"]) and not filter_change:
        return
    try:
        if mode != c["mode"] or filter_change:
            rig("M", c["mode"], str(c["rx_filter_hz"]))
        if freq != c["frequency"] or mode != c["mode"]:
            rig("F", str(c["frequency"]))
    except ValueError as error:
        detail = dial_problem(c, check_filter=True)
        raise DialMismatch(f"{error} {detail or 'Check the radio settings.'}") from error
    # Some rigs acknowledge a write before the new VFO is readable. Poll only,
    # then leave the modem stopped if the radio has held its previous setting.
    until = time.monotonic() + 2
    while True:
        problem = dial_problem(c, check_filter=True)
        if not problem:
            return
        if time.monotonic() >= until:
            raise DialMismatch(problem)
        time.sleep(.1)


def confirm_hop(station, visits):
    target, probe, since = visits.confirming
    while True:
        if dial_ok(dict(visits.c, frequency=target, answer=True)) and rig("t") == ["0"]:
            discovery.note(station, "retune", target, from_hz=visits.dial,
                           latency_ms=round(1000 * (time.monotonic() - since)))
            if not visits.away and not probe:
                visits.index += 1
            visits.arrived(target, probe)
            return
        if time.monotonic() - since >= 2:
            raise ValueError("Waiting for scheduled dial readback. The modem is stopped.")
        time.sleep(.1)


def hop(station, visits, target, probe):
    # The old modem has exited. Verify the old dial before writing and the new
    # dial before enabling any modem. An ambiguous write is never repeated.
    profile = visits.c
    if station.read() != profile or not in_schedule(profile):
        raise ValueError("Profile or operating window changed before the visit.")
    if not dial_ok(dict(profile, frequency=visits.dial, answer=True)) or rig("t") != ["0"]:
        raise ValueError("Retune deferred: the expected simplex dial and idle PTT are required.")
    visits.confirming = (target, probe, time.monotonic())
    try:
        if target != visits.dial:
            rig("F", str(target))
    except ValueError:
        visits.confirming = None  # An explicit negative rigctld acknowledgment.
        raise
    confirm_hop(station, visits)


def check_audio(c, env):
    for kind, key in (("sources", "PULSE_SOURCE"), ("sinks", "PULSE_SINK")):
        if kind == "sinks" and not c["answer"]:
            continue
        result = subprocess.run(["pactl", "list", "short", kind], env=env, capture_output=True,
                                timeout=2, text=True)
        if result.returncode or not any(line.split()[1:2] == [env[key]] for line in result.stdout.splitlines()):
            raise ValueError("Waiting for the registered radio audio " + kind + ".")


def ini(c, announcement_ptt=False, *, live_meter=False):
    # Every key comes from the gateway profile. No interactive Mercury keys or
    # station encryption keys are read. The modem's own beacon is the only timer.
    ptt = "hamlib" if c["answer"] or announcement_ptt else "none"
    enabled = str(c["beacon"]).lower()
    return f"""[main]
callsign = {c['callsign']}
sound_system = pulse
input_device = default
output_device = default
arq_tcp_base_port = {PORT}
ui_enabled = {str(live_meter).lower()}
ui_port = {spectrum.PORT}
ui_protocol = ws
waterfall_enabled = {str(live_meter).lower()}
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
busy_detect = {str(c['busy_detect']).lower()}
busy_threshold_db = {c['busy_threshold_db']}
busy_hysteresis_db = {c['busy_hysteresis_db']}
busy_on_debounce_ms = {c['busy_on_debounce_ms']}
busy_hang_ms = {c['busy_hang_ms']}
busy_reseed_on_hop = {str(c['busy_reseed_on_hop']).lower()}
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
    def __init__(self, station, c, visits=None):
        self.station, self.profile = station, c
        self.direct = files.Direct(self)
        self.codec = self.file_rx = self.carousel = None
        self.carousel_note = ""
        self.broadcast_mode = None
        self.file_key_count = 0
        self.visits = visits or discovery.Visits(c)
        self.away = self.visits.away
        self.c = dict(c, frequency=self.visits.dial, answer=c["answer"] and not self.away,
                      monitor=c["monitor"] or c["scan"], beacon=c["beacon"] and not c["scan"])
        self.probe = self.visits.probe
        self.next_probe_call = None
        if self.probe:
            self.c["bandwidth"] = self.probe["bandwidth"]
        self.visit = secrets.token_hex(8)
        self.target = self.ack = self.broadcast = None
        self.wire_ready = self.hold = False
        self.attempted = self.visits.attempted
        self.activity = time.monotonic()
        self.pend_start = self.incoming = None
        self.version = None
        self.buffer_at = 0
        self.defer_reason = None
        self.tx_deferred = False
        self.raw_observation = self.sparse_monitor = None
        self.last_measure = 0
        self.cpu = None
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
        self.mail = None
        self.mail_cleanup = set()
        self.keyboard = Keyboard(self)
        self.meter = spectrum.SpectrumMeter()
        self.detector_edge = None
        self.last_edge_stored = None
        self.rx_filter = None
        self.last_saved = 0
        self.stopping = False

    def receiving(self):
        return (self.ready and self.keyed is None and not self.peer and not self.hold and not self.stopping
                and self.state in ("Listening", "Monitoring", "Discovery visit"))

    def publish(self, force=False):
        if not force and time.monotonic() - self.last_saved < 2:
            return
        self.last_saved = time.monotonic()
        # ARQ can disconnect before the modem finishes sending its last frame.
        # Keep the protocol state internally, but never advertise receive while keyed.
        state = self.state
        if self.keyed is not None and state in ("Listening", "Monitoring", "Discovery visit"):
            state = "Transmitting"
        atomic(self.station.live, dict(state=state, peer=self.peer, busy=self.channel_busy,
               meter=self.meter.snapshot() if self.receiving() else {"reason": "Paused during radio activity"},
               detector=detector.settings(self.c), detector_edge=self.detector_edge, rx_filter_hz=self.rx_filter,
               updated=int(time.time()), transfers={"mode":self.broadcast_mode, "codec":self.codec is not None,
                    "running":self.carousel is not None,"note":self.carousel_note,"direct":self.direct.notice},
               keyboard=self.keyboard.view(), stats=self.stats, keyed=self.keyed is not None,
               dial=self.visits.dial, home=self.profile["frequency"], visit=self.visit, away=self.away,
               pending=self.hold, can_probe=self.profile["probes"] and not self.away and not self.blocked(),
               can_announce=self.eligible() and self.profile["announcements"] == "manual",
               datac16_tx =self.wire_ready if self.away and not self.probe and self.profile["announcements"] != "off" else None,
               broadcast_connected=self.broadcast is not None, version=self.version, defer_reason=self.defer_reason,
               next_visit_utc=int(time.time() + max(0, self.visits.deadline - time.monotonic())) if self.profile["scan"] and not self.probe else None))

    def begin_contact(self, result):
        with self.station.database() as db:
            self.contact = db.execute("""INSERT INTO contacts(start,peer,frequency,bandwidth,result,stats)
                  VALUES(?,?,?,?,?,?)""", (int(time.time()), self.peer, self.visits.dial,
                  self.c["bandwidth"] if self.probe else self.stats["link_bandwidth"], result, json.dumps(self.stats))).lastrowid
            db.execute("DELETE FROM contacts WHERE id NOT IN (SELECT id FROM contacts ORDER BY id DESC LIMIT 200)")

    def finish(self, reason):
        self.direct.reset()
        if self.contact:
            elapsed = max(time.monotonic() - self.started, .001)
            if (self.probe or self.keyboard.active) and not self.stats.get("connected"):
                self.stats.update(attempt_s=round(elapsed, 2), duration_s=None, host_bps=None)
            else:
                self.stats.update(duration_s=round(elapsed, 2), host_bps=round(8 * (self.stats["tx_bytes"] + self.stats["rx_bytes"]) / elapsed, 2))
            with self.station.database() as db:
                db.execute("UPDATE contacts SET end=?,result=?,stats=? WHERE id=?",
                           (int(time.time()), reason, json.dumps(self.stats), self.contact))
        if self.mail:
            exchange, self.mail = self.mail, None
            task = asyncio.create_task(exchange.close(graceful=reason == "Disconnected"))
            self.mail_cleanup.add(task)
            task.add_done_callback(self.mail_cleanup.discard)
        self.keyboard.ended(reason)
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
        if self.mail and cmd in ("BUFFER", "DISCONNECTED", "IAMALIVE"):
            self.mail.native_control(line)
        if line in ("OK", "WRONG", "BUSY") and self.ack and not self.ack.done():
            self.ack.set_result(line)
        if cmd in ("PENDING", "CANCELPENDING", "CONNECTED", "DISCONNECTED", "PTT", "BUSY", "MONITOR", "CQFRAME"):
            self.activity = time.monotonic()
            if line != "PTT ON":
                (self.station.runtime / "permit").unlink(missing_ok=True)
                if self.away and self.attempted:
                    (self.station.runtime / "inhibit").touch()
        if cmd == "MODE" and len(parts)==3:
            self.broadcast_mode = "DATAC3" if parts[1:]==["1","DATAC3"] else None
        if line == "PENDING":
            if not self.hold:
                self.pend_start = time.monotonic()
            self.hold = True
        elif line == "CANCELPENDING":
            self.end_pending("cancelled")
        if self.probe and self.contact and not self.stats.get("connected") and line in ("WRONG", "BUSY") and self.ack is None:
            self.finish("Modem refused connect" if line == "WRONG" else "Channel busy at connect")
        if line in ("WRONG", "BUSY") and self.keyboard.calling() and self.ack is None:
            self.finish("Modem refused the call" if line == "WRONG" else "Channel busy at connect")
            self.state = "Listening"
        if cmd == "CONNECTED" and len(parts) == 4:
            peer, dest, bw = parts[1:]
            if self.keyboard.calling() and peer == self.c["callsign"]:
                if dest != self.peer or bw not in ("500", "2300", "2750"):
                    raise ValueError("Unexpected station answered a keyboard call.")
                self.stats.update(connected=True, setup_s=round(time.monotonic()-self.started, 2), link_bandwidth=int(bw))
                self.started = time.monotonic()
                self.end_pending("connected")
                if self.mail:
                    self.mail.native_control(line)
                self.state = "Winlink connected" if self.mail else "Keyboard connected"
                self.keyboard.notice = "Connected to " + dest
                self.publish(True)
                return
            if self.probe and self.contact:
                if peer != self.c["callsign"] or dest != self.probe["call"] or not self.attempted:
                    raise ValueError("Unexpected peer for the operator-directed test.")
                self.stats.update(connected=True, setup_s=round(time.monotonic() - self.started, 2))
                with self.station.database() as db:
                    db.execute("UPDATE contacts SET result='Connected',stats=? WHERE id=?", (json.dumps(self.stats), self.contact))
                self.started = time.monotonic()
                self.hold = False
                self.state = "ARQ test connected"
                self.publish(True)
                return
            if not self.ready or not self.c["answer"] or dest != self.c["callsign"] or not CALL.fullmatch(peer) or bw not in ("500", "2300", "2750"):
                raise ValueError("Unexpected ARQ connection. Modem stopped.")
            self.finish("Replaced")
            self.peer = peer
            self.started = time.monotonic()
            self.stats = dict(rx_bytes=0, tx_bytes=0, disconnect_retries=0, repeat_requests=0,
                              direction="inbound", connected=True, link_bandwidth=int(bw), version=self.version, announcement=discovery.preceding(self.station, peer),
                              setup_s=round(self.started - self.pend_start, 2) if self.pend_start is not None else None)
            self.hold = False
            self.incoming = self.pend_start = None
            self.begin_contact("In progress")
            self.keyboard.inbound()
            self.state = "Connected"
            self.reply(self.c["callsign"] + " Mercury gateway. Type HELP.")
        elif cmd == "DISCONNECTED":
            self.end_pending("disconnected")
            self.finish("No connection" if (self.probe or self.keyboard.active) and not self.stats.get("connected") else "Disconnected")
            self.state = "Listening" if self.c["answer"] else "Monitoring"
        elif line in ("BUSY ON", "BUSY OFF"):
            self.channel_busy = line.endswith("ON")
        elif line == "PTT ON":
            if not self.c["answer"] and not (self.away and self.attempted):
                raise ValueError("Unexpected modem PTT request in monitor mode.")
            if self.keyed is None:
                self.keyed = time.monotonic()
                self.file_key_count += 1
        elif line == "PTT OFF":
            self.keyed = None
        elif cmd == "SN" and re.fullmatch(r"SN -?\d{1,3}(?:\.\d+)?", line):
            self.stats["snr"] = float(parts[1])
        elif m := re.fullmatch(r"BITRATE \((\d{1,4})\) (\d{1,8}) BPS", line):
            code, rate = map(int, m.groups())
            self.stats.update(bps=rate, modulation=MODULATION.get(code, f"Code {code}"))
        elif cmd == "BUFFER" and len(parts) == 2 and re.fullmatch(r"\d{1,10}", parts[1]):
            self.buffer_at = time.monotonic()
            self.stats["queued_bytes"] = int(parts[1])
        elif cmd == "CQFRAME" and len(parts) == 3 and parts[2].isdigit():
            self.heard(parts[1], self.c["frequency"], "", int(parts[2]), None)
        elif cmd == "MONITOR" and len(parts) >= 4:
            fields = dict(s.split("=", 1) for s in parts[3:] if "=" in s)
            snr = fields.get("SNR", "")
            if re.fullmatch(r"-?\d{1,3}(?:\.\d+)?", snr):
                bw = fields.get("BW", "")
                if parts[1:3] == ["DATAC16", "STATION"] and fields.get("LAYOUT") == "2":
                    call, grid, freq = fields.get("CALL", ""), fields.get("GRID"), fields.get("FREQ", "")
                    if not call and not freq and not grid and not bw:
                        self.sparse_snr(float(snr))
                    elif (discovery.WIRE_CALL.fullmatch(call) and (grid is None or GRID.fullmatch(grid))
                            and (not freq or (freq.isdigit() and int(freq) <= 4294967295))
                            and (not bw or bw in ("500", "2300", "2750"))):
                        self.announcement((call, (int(freq) or None) if freq else None, grid, int(bw) if bw else None),
                                          float(snr), "MONITOR")
                elif parts[2] == "CQ" and bw in ("500", "2300", "2750"):
                    self.heard(fields.get("FROM", ""), self.visits.dial, "", int(bw), float(snr))
        self.publish(force=cmd in ("PTT", "DISCONNECTED"))

    def announcement(self, values, snr, source):
        now = time.monotonic()
        if source == "KISS" and self.sparse_monitor and now - self.sparse_monitor[0] < 1.5:
            snr, source = self.sparse_monitor[1], "KISS+MONITOR"
            self.sparse_monitor = None
        observation = discovery.record(self.station, self.visits.dial, values, snr, source)
        self.raw_observation = (now, observation, values) if source == "KISS" else None
        call, freq, grid, bw = values
        if freq and bw:
            self.heard(call, freq, grid or "", bw, snr)

    def sparse_snr(self, snr):
        # Old monitors name the layout but supply no identity. Pair opposite
        # socket deliveries within less than half one 3.1 s DATAC16 frame.
        now = time.monotonic()
        if self.raw_observation and now - self.raw_observation[0] < 1.5:
            _, ident, (call, freq, grid, bw) = self.raw_observation
            with self.station.database() as db:
                db.execute("UPDATE announcements SET snr_db=?,source='KISS+MONITOR' WHERE id=?", (snr, ident))
                db.execute("UPDATE gateway_heard SET snr_db=?,source='KISS+MONITOR' WHERE id=?", (snr, ident))
            if freq and bw:
                self.heard(call, freq, grid or "", bw, snr)
            self.raw_observation = None
        else:
            self.sparse_monitor = (now, snr)

    def end_pending(self, reason):
        if self.incoming and not self.contact:
            discovery.note(self.station, "missed_call", self.visits.dial, peer=self.incoming,
                           reason=reason, announcement=discovery.preceding(self.station, self.incoming),
                           wait_s=round(time.monotonic() - self.pend_start, 2) if self.pend_start is not None else None)
        self.incoming = self.pend_start = None
        self.hold = False

    def blocked(self):
        if self.peer or self.stopping:
            return "ARQ session"
        if self.hold or self.incoming:
            return "Pending call or decoder hold"
        if self.keyed is not None:
            return "Transmitting"
        if self.channel_busy:
            return "Channel busy"
        if not self.ready or time.monotonic() - self.buffer_at > 15 or self.stats.get("queued_bytes") != 0:
            return "Waiting for an idle modem report"
        if time.monotonic() - self.activity < discovery.QUIET:
            return "Waiting for a quiet channel"
        return None

    def eligible(self):
        return (self.away and not self.probe and self.profile["announcements"] != "off" and self.wire_ready and
                self.broadcast is not None and not self.attempted and self.target is None and not self.blocked())

    async def broadcast_rx(self):
        while True:
            writer = None
            try:
                reader, writer = await asyncio.open_connection("127.0.0.1", 8100, limit=8192)
                self.broadcast = writer
                async for command, frame in discovery.kiss_frames(reader):
                    if command == 2:
                        if self.file_rx and self.broadcast_mode=="DATAC3":
                            try:
                                self.file_rx.feed(frame)
                            except (ValueError,OSError):
                                self.carousel_note="A received file could not be saved."
                        continue
                    values = discovery.decode_frame(frame)
                    if not values:
                        continue
                    self.activity = time.monotonic()
                    (self.station.runtime / "permit").unlink(missing_ok=True)
                    self.announcement(values, None, "KISS")
            except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
                pass  # Loss of the optional broadcast port must not end ARQ.
            finally:
                self.broadcast = None
                if writer:
                    writer.close()
            await asyncio.sleep(5)

    async def tnc_ack(self, command):
        self.ack = asyncio.get_running_loop().create_future()
        try:
            self.control.write(command.encode("ascii") + b"\r")
            await self.control.drain()
            return await asyncio.wait_for(self.ack, 4) == "OK"
        finally:
            self.ack = None

    def requested_probe(self):
        path = self.station.runtime / "probe-request"
        if self.away or not self.profile["probes"] or not path.exists():
            return None
        try:
            req = json.loads(path.read_text())
            path.unlink(missing_ok=True)
            if (req["revision"] == self.profile["revision"] and req["visit"] == self.visit
                    and time.monotonic() < req["expires"] and not self.blocked()):
                return discovery.heard_station(self.station, req["id"])
        except (FileNotFoundError, KeyError, ValueError):
            pass
        return None

    async def probe_tick(self):
        if not self.attempted:
            if self.blocked():
                # A busy remote channel is a measured deferral. Do not leave a
                # request armed indefinitely for a caller who has left the page.
                if time.monotonic() >= self.visits.deadline:
                    discovery.note(self.station, "probe_deferred", self.visits.dial, reason=self.blocked(), announcement=self.probe)
                    self.attempted = self.visits.attempted = True
                return
            if (not await asyncio.to_thread(dial_ok, dict(self.c, answer=True)) or
                    await asyncio.to_thread(rig, "t") != ["0"] or self.blocked() or
                    self.station.read() != self.profile or not in_schedule(self.profile)):
                return
            self.attempted = self.visits.attempted = True
            self.started = time.monotonic()
            self.peer = self.probe["call"]
            self.stats = dict(rx_bytes=0, tx_bytes=0, direction="outbound test", announcement=self.probe,
                              version=self.version, connected=False)
            self.begin_contact("Testing link")
            atomic(self.station.runtime / "probe-ptt", dict(visit=self.visit, revision=self.profile["revision"],
                   operating_settings=detector.operating_settings(self.profile),
                   id=self.probe["id"], dial=self.visits.dial, expires=time.monotonic() + 135))
            self.control.write(f"CONNECT {self.c['callsign']} {self.peer}\r".encode("ascii"))
            await self.control.drain()
            self.state = "Testing ARQ link"
        elif self.contact and self.stats.get("connected"):
            elapsed = time.monotonic() - self.started
            if elapsed > 10:
                self.hangup()
            if elapsed > 55:
                raise ValueError("Operator-directed ARQ test timed out.")

    async def visit_tick(self):
        if self.carousel: return
        request = self.requested_probe()
        if self.probe:
            await self.probe_tick()
        target = request["advertised_hz"] if request else self.visits.target()
        if target:
            reason = self.blocked()
            if reason != self.defer_reason and reason:
                discovery.note(self.station, "visit_deferred", self.visits.dial, reason=reason, target_hz=target)
            self.defer_reason = reason
            if reason:
                return
            before = self.activity
            if not await asyncio.to_thread(dial_ok, dict(self.c, answer=True)) or await asyncio.to_thread(rig, "t") != ["0"]:
                self.defer_reason = "Radio dial, simplex or PTT unavailable"
                return
            if self.activity != before or self.blocked():
                return
            if not await self.tnc_ack("LISTEN OFF"):
                self.activity = time.monotonic()
                return
            if self.blocked() or self.activity != before:
                if self.c["answer"] and not self.peer:
                    if not await self.tnc_ack("LISTEN ON"):
                        raise ValueError("Could not restore incoming listening.")
                return
            self.next_probe_call = request
            self.target = target
            return
        if (self.away and not self.probe and self.profile["announcements"] == "automatic" and not self.attempted
                and self.channel_busy and not self.tx_deferred):
            discovery.note(self.station, "announcement_deferred", self.visits.dial, reason="Channel busy")
            self.tx_deferred = True
        if not self.eligible():
            return
        if self.profile["announcements"] == "manual":
            path = self.station.runtime / "request"
            try:
                req = json.loads(path.read_text())
            except FileNotFoundError:
                return
            path.unlink(missing_ok=True)
            if (req.get("visit") != self.visit or req.get("revision") != self.profile["revision"] or
                    req.get("dial") != self.visits.dial or time.monotonic() >= req.get("expires", 0)):
                return
        if (await asyncio.to_thread(rig, "t") != ["0"] or not await asyncio.to_thread(dial_ok, dict(self.c, answer=True))
                or not self.eligible() or self.station.read() != self.profile or not in_schedule(self.profile)):
            return
        self.attempted = self.visits.attempted = True
        self.activity = time.monotonic()
        atomic(self.station.runtime / "permit", dict(revision=self.profile["revision"], dial=self.visits.dial,
               visit=self.visit, expires=time.monotonic() + 2))
        self.broadcast.write(discovery.kiss_frame(discovery.station_frame(self.profile)))
        await self.broadcast.drain()
        discovery.note(self.station, "announcement_submitted", self.visits.dial, advertised_hz=self.profile["frequency"])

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
        if self.keyboard.session and not self.keyboard.active:
            self.keyboard.lines.append(("board", message))
        self.stats["tx_bytes"] += len(payload)

    def on_data(self, chunk):
        if not self.peer or self.stopping:
            return
        self.stats["rx_bytes"] += len(chunk)
        if self.probe:
            return  # Measure the greeting without executing or answering its contents.
        if self.mail:
            self.mail.receive(chunk)
            return
        self.keyboard.receive(chunk)
        if self.keyboard.active:
            self.publish()
            return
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
        if self.direct.line(line): return
        self.commands += 1
        if self.commands > 32 or line.upper() in ("BYE", "QUIT"):
            self.hangup()
            return
        cmd, _, arg = line.strip().partition(" ")
        cmd = cmd.upper()
        if cmd == "CHAT":
            self.keyboard.notice = self.peer + " requested the keyboard."
            self.reply("Operator paged. The bulletin board remains available.")
        elif cmd == "INFO":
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
            number = self.station.add_post(self.peer, arg.strip())
            self.reply(f"Saved public message {number}.")
        else:
            self.reply("INFO / LIST / READ number / " + ("POST public text / " if self.c["posts"] else "") + "CHAT / BYE")

    async def startup(self, rd):
        cmds = ["LISTEN OFF", "MYCALL " + self.c["callsign"], "BW" + str(self.c["bandwidth"]),
                "BUSYDETECT ON" if self.c["busy_detect"] else "BUSYDETECT OFF",
                "MONITOR ON" if self.c["monitor"] else "MONITOR OFF"]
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
        if self.away and not self.probe and self.profile["announcements"] != "off":
            # A positive command response from the running modem is required.
            self.control.write(b"BEACONMODE 8\r")
            await self.control.drain()
            while True:
                line = (await rd.readuntil(b"\r")).decode("ascii", "replace").strip()
                if line in ("OK", "WRONG", "BUSY"):
                    self.wire_ready = line == "OK"
                    break
                self.on_control(line)
        self.ready = True
        self.state = "Discovery visit" if self.away else "Listening" if self.c["answer"] else "Monitoring"
        self.publish(True)

    async def controls(self, reader):
        while True:
            raw = await reader.readuntil(b"\r")
            line = raw.decode("ascii", "replace").strip()
            if line == "PTT OFF" and self.keyed is not None and not self.peer:
                # A detached final frame has no contact left to hold the radio.
                # Keep the TX interlock until the assigned rig confirms release.
                await asyncio.to_thread(require_idle)
            self.on_control(line)

    async def payloads(self, reader):
        while True:
            chunk = await reader.read(1024)
            if not chunk:
                raise ConnectionError("Modem data socket closed.")
            self.on_data(chunk)
            await self.data.drain()

    async def diagnostics(self, reader):
        while line := await reader.readline():
            if b"channel " in line and b"floor=" in line:
                edge = detector.transition(line)
                if edge:
                    self.meter.anchor(edge["floor_db"])
                    self.detector_edge = dict(ts=int(time.time()), **edge)
                    now = time.monotonic()
                    if self.last_edge_stored is None or now - self.last_edge_stored >= 30:
                        discovery.note(self.station, "detector_transition", self.visits.dial,
                                       **edge, **detector.settings(self.c))
                        self.last_edge_stored = now
            m = re.search(rb"Incoming connection from ([A-Z0-9-]{1,9}) on ([A-Z0-9-]+|\(primary\)) \(pending\)", line)
            if m and not self.peer and self.c["answer"] and m[2].decode() in (self.c["callsign"], "(primary)"):
                self.incoming = m[1].decode()
                self.hold = True
                if self.pend_start is None:
                    self.pend_start = time.monotonic()
            if re.search(rb"(audio|pulse|capture|playback).{0,45}(error|failed|overrun|underrun|xrun)", line, re.I):
                if time.monotonic() - getattr(self, "last_audio_error", 0) > 5:
                    discovery.note(self.station, "audio_error", self.visits.dial, reason="modem reported an audio error")
                    self.last_audio_error = time.monotonic()
            if not self.contact:
                continue
            if b"Disconnect tx retry=" in line:
                self.stats["disconnect_retries"] = self.stats.get("disconnect_retries", 0) + 1
            elif re.search(rb"rx round lv=\d+ unheard: asking again", line):
                self.stats["repeat_requests"] = self.stats.get("repeat_requests", 0) + 1

    def stop_file(self, message):
        current,self.carousel=self.carousel,None
        if current:
            current["frames"].close()
        self.carousel_note=message

    def start_file(self, ident, seconds):
        if (not self.codec or self.broadcast_mode!="DATAC3" or not self.broadcast or self.carousel or
                self.keyboard.unavailable() or self.target or not self.profile["busy_detect"]):
            raise ValueError("Wait for a clear home dial and an idle DATAC3 modem with busy detection.")
        if type(seconds) is not int or not 10<=seconds<=300:
            raise ValueError("Choose a broadcast limit between 10 and 300 seconds.")
        row=files.lookup(self.station,ident,"outgoing")
        self.carousel=dict(frames=self.codec.frames(row["name"],row["data"],1),deadline=time.monotonic()+seconds,
                           waiting=None,keys=self.file_key_count,count=0)
        self.carousel_note="Broadcast queued for the confirmed home dial."

    async def file_tick(self):
        cur=self.carousel
        if not cur:
            return
        now=time.monotonic()
        if (now>=cur["deadline"] or self.peer or self.incoming or self.hold or self.away or self.target or
                self.stopping or not self.broadcast or self.station.read()!=self.profile):
            self.stop_file("Broadcast stopped. An in-flight frame may finish.")
            return
        if cur["waiting"] is not None:
            if self.file_key_count>cur["keys"] and self.keyed is None:
                cur["waiting"]=None
            elif now-cur["waiting"]>20:
                self.stop_file("No confirmed modem key-and-release cycle. Broadcast stopped.")
            return
        if self.blocked() or self.channel_busy is not False or self.broadcast_mode!="DATAC3":
            return
        activity=self.activity
        if (not await asyncio.to_thread(dial_ok,self.c) or await asyncio.to_thread(rig,"t")!=["0"] or self.activity!=activity or
                self.carousel is not cur or self.keyboard.unavailable(ignore_file=True) or not in_schedule(self.profile)):
            return
        frame=next(cur["frames"],None)
        if frame is None:
            self.stop_file("One broadcast pass completed. Receivers confirm recovery locally.")
            return
        cur["keys"]=self.file_key_count
        cur["waiting"]=now
        self.broadcast.write(discovery.kiss_frame(frame, command=3))
        await self.broadcast.drain()
        cur["count"]+=1
        self.carousel_note=f"Submitted {cur['count']} DATAC3 frames."

    def expire_call(self):
        if not self.contact or self.stats.get("connected") or not (self.probe or self.keyboard.calling()):
            return False
        if time.monotonic() - self.started < CALL_TIMEOUT:
            return False
        # DISCONNECT can leave a 27-second MFSK500 frame playing. End this
        # modem instance so cleanup releases CAT and the supervisor verifies RX
        # before opening a fresh listener. Never reconnect the expired call.
        self.ready = False
        self.finish("No connection")
        self.state = "Call timed out · stopping transmission" if self.keyed is not None else "Call timed out · checking PTT"
        self.publish(True)
        return True

    async def guard(self, env):
        next_probe = next_ping = 0
        if self.codec:
            self.control.write(b"MODE\r")
        while True:
            await asyncio.sleep(1)
            saved = self.station.read()
            if not in_schedule(self.profile):
                return
            if saved != self.profile:
                detector_only = detector.operating_settings(saved) == detector.operating_settings(self.profile)
                if not (detector_only and (self.hold or self.peer or self.keyed is not None or self.stats.get("queued_bytes"))):
                    return
            if self.carousel:
                await self.file_tick()
            if time.monotonic() >= next_ping:
                self.control.write(b"BUFFER\r")
                await self.control.drain()
                next_ping = time.monotonic() + 10
            if time.monotonic() - self.last_control > 45:
                raise ValueError("Modem control heartbeat expired.")
            if self.keyed is not None and time.monotonic() - self.keyed > 75:
                raise ValueError("Transmit watchdog expired.")
            if self.expire_call():
                return
            if self.started and time.monotonic() - self.started > 900:
                self.hangup()
                if time.monotonic() - self.started > 940:
                    raise ValueError("ARQ session time limit expired.")
            if time.monotonic() >= next_probe:
                await asyncio.to_thread(check_audio, dict(self.c, answer=self.c["answer"] or self.probe is not None
                                            or (self.away and self.profile["announcements"] != "off")), env)
                self.rx_filter = await asyncio.to_thread(require_dial, self.c)
                next_probe = time.monotonic() + 3
            if self.profile["scan"] or self.profile["probes"]:
                await self.visit_tick()
                if self.target:
                    return
            if self.cpu and time.monotonic() - self.last_measure >= 60:
                self.stats["cpu_pct"] = self.cpu.percent()
                discovery.note(self.station, "modem_sample", self.visits.dial, cpu_pct=self.stats["cpu_pct"], version=self.version)
                self.last_measure = time.monotonic()
            self.publish()

    async def run(self, env):
        cfg = self.station.runtime / "gateway.ini"
        announce = self.away and (self.probe is not None or self.profile["announcements"] != "off")
        cfg.write_text(ini(self.c, announcement_ptt=announce, live_meter=self.c["busy_detect"]))
        for name in ("permit", "request", "inhibit", "probe-request", "probe-ptt"):
            (self.station.runtime / name).unlink(missing_ok=True)
        if self.away:
            atomic(self.station.runtime / "visit", dict(visit=self.visit, dial=self.visits.dial, probe=self.probe["id"] if self.probe else None))
        else:
            (self.station.runtime / "visit").unlink(missing_ok=True)
        proc = await asyncio.create_subprocess_exec("mercury", "-C", str(cfg), "-v", env=env,
                 cwd=self.station.runtime, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                 stderr=asyncio.subprocess.STDOUT)
        self.cpu = discovery.CPU(proc.pid)
        self.cpu.percent()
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
            if files.ASSET.is_file():
                try:
                    self.codec=files.Codec()
                    self.file_rx=files.Receiver(self.codec,self.station)
                except (OSError,AttributeError,ValueError):
                    self.codec=None
                    self.carousel_note="Mercury broadcast codec unavailable."
            tasks.extend(asyncio.create_task(coro) for coro in (self.controls(rd), self.payloads(data)))
            tasks.append(asyncio.create_task(self.broadcast_rx()))
            if self.c["busy_detect"]:
                tasks.append(asyncio.create_task(spectrum.watch(self)))
            tasks.append(asyncio.create_task(self.keyboard.serve()))
            tasks.append(asyncio.create_task(self.guard(env)))
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
            if tasks[-1] not in done:
                raise ConnectionError("Mercury stopped or disconnected.")
        finally:
            self.ready = False
            self.stop_file("Station stopped.")
            if self.file_rx:
                self.file_rx.close()
            (self.station.runtime / "permit").unlink(missing_ok=True)
            (self.station.runtime / "probe-ptt").unlink(missing_ok=True)
            for task in tasks:
                task.cancel()
            if proc.returncode is None:
                proc.terminate()
                if self.keyed is not None:
                    # Release immediately even if the audio thread is still draining.
                    with contextlib.suppress(OSError, ValueError):
                        await asyncio.to_thread(rig, "T", "0")
                try:
                    await asyncio.wait_for(proc.wait(), 3)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
            for writer in (self.control, self.data):
                if writer:
                    writer.close()
            await asyncio.gather(*tasks, return_exceptions=True)
            if self.target is None and (self.c["answer"] or announce):
                with contextlib.suppress(OSError, ValueError, subprocess.SubprocessError):
                    await asyncio.to_thread(rig, "T", "0")
            self.end_pending("modem stopped")
            self.finish("Modem stopped")
            await asyncio.gather(*self.mail_cleanup, return_exceptions=True)


def version_line(banner):
    # -V on the signed ARM64 package colors its banner even when redirected.
    clean = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", banner)
    return next((line.strip()[:100] for line in clean.splitlines()
                 if re.search(r"\d+\.\d+",line)),None)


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
    try:
        result = subprocess.run(["mercury", "-V"], capture_output=True, text=True, timeout=3)
        version = version_line(result.stdout + "\n" + result.stderr)
    except (OSError, subprocess.SubprocessError):
        version = None
    last_error = None
    with station.database() as db:
        db.execute("UPDATE contacts SET end=?, result='Station restarted' WHERE end IS NULL", (int(time.time()),))
    try:
        while True:
            if proxy.returncode is not None:
                raise OSError("Private CAT relay exited.")
            try:
                c = validate(station.read(), capable, os.getenv("GW_PTT") == "true")
                if previous != c or not in_schedule(c):
                    visits = discovery.Visits(c)
                    tuned = False
                previous = c
                if not in_schedule(c):
                    message = "Outside operating schedule"
                elif not (station.runtime / "cat").exists():
                    message = "Waiting for the radio session"
                else:
                    if visits.confirming:
                        await asyncio.to_thread(confirm_hop, station, visits)
                    current = dict(c, frequency=visits.dial, answer=c["answer"] or c["announcements"] != "off" or visits.probe is not None)
                    await asyncio.to_thread(check_audio, current, env)
                    if not tuned:
                        await asyncio.to_thread(tune, current)
                        tuned = True
                    await asyncio.to_thread(require_dial, current)
                    if current["answer"]:
                        await asyncio.to_thread(require_idle)
                    host = Host(station, c, visits)
                    host.version = version
                    last_error = None
                    await host.run(env)
                    if host.target:
                        # Recheck ownership, PTT, split and readback after the
                        # modem exits. No delayed broadcast can follow this hop.
                        await asyncio.to_thread(hop, station, visits, host.target, host.next_probe_call)
                    continue
            except DialMismatch as error:
                tuned = True  # Observe the VFO; do not reissue the rejected tune every four seconds.
                message = str(error)
            except RadioOffline as error:
                tuned = False
                message = str(error)
            except (ValueError, OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, subprocess.SubprocessError) as error:
                message = str(error) or "Modem timed out."
            if previous and message != last_error and "audio" in message.lower():
                discovery.note(station, "audio_error", visits.dial, reason=message[:120])
            last_error = message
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
