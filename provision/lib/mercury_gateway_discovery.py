"""Mercury DATAC16 layout 2, discovery visits and measurements for a single radio."""
import asyncio
import datetime as dt
import json
import os
from pathlib import Path
import random
import re
import struct
import time

import mercury_gateway_detector as detector

DISCOVERY = dict(scan=False, calling=[], visit_interval=900, dwell=45, jitter=60, announcements="off", probes=False)
ALPHABET = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/."
BANDWIDTH = (0, 500, 2300, 2750)
WIRE_CALL = re.compile(r"[A-Z0-9./-]{1,9}")
QUIET = 5


def validate_plan(c, ptt):
    channels = c["calling"]
    if len(channels) > 16 or any(type(f) is not int or not 1 <= f <= 4294967295
                                 or f == c["frequency"] for f in channels) or len(set(channels)) != len(channels):
        raise ValueError("Use up to 16 distinct calling frequencies in Hz, separate from the service dial.")
    if c["scan"] and (not channels or c["beacon"]):
        raise ValueError("Choose at least one calling dial and disable the independent home beacon before scanning.")
    if not (30 <= c["visit_interval"] <= 86400 and 15 <= c["dwell"] <= 3600 and
            0 <= c["jitter"] < c["visit_interval"]):
        raise ValueError("Check the visit interval, dwell, and random offset. The offset must be shorter than the interval.")
    if c["probes"] and not ptt:
        raise ValueError("Operator-directed ARQ tests require managed PTT.")
    if c["announcements"] not in ("off", "manual", "automatic"):
        raise ValueError("Unknown discovery announcement policy.")
    if c["announcements"] != "off" and not (c["scan"] and ptt and c["frequency"] <= 4294967295):
        raise ValueError("Announcements require scheduled visits, managed PTT and an encodable listening dial.")


def station_frame(c):
    call = sum(ALPHABET.index(ch) * 40**i for i, ch in enumerate(c["callsign"]))
    a, b, x, y = c["grid"][:4]
    grid = ((ord(a) - 65) * 18 + ord(b) - 65) * 100 + int(x + y) + 1
    return b"\xe2" + call.to_bytes(6, "little") + struct.pack("<IHB", c["frequency"], grid, BANDWIDTH.index(c["bandwidth"]))


def decode_frame(raw):
    if len(raw) != 14 or raw[0] != 0xe2:
        return None
    value = int.from_bytes(raw[1:7], "little")
    call = ""
    while value:
        value, idx = divmod(value, 40)
        call += ALPHABET[idx]
    freq, loc, bw = struct.unpack("<IHB", raw[7:])
    if not WIRE_CALL.fullmatch(call) or loc > 32400:
        return None
    grid = ""
    if loc:
        fields, digits = divmod(loc - 1, 100)
        grid = f"{chr(65 + fields // 18)}{chr(65 + fields % 18)}{digits:02d}"
    return call, freq or None, grid or None, BANDWIDTH[bw & 3] or None


def kiss_frame(raw, command=3):
    # Raw TX uses MODEM_FRAME (3). Mercury returns received file data as CMD_DATA (2).
    return b"\xc0" + (bytes([command]) + raw).replace(b"\xdb", b"\xdb\xdd").replace(b"\xc0", b"\xdb\xdc") + b"\xc0"


async def kiss_frames(reader):
    while True:
        packet = (await reader.readuntil(b"\xc0"))[:-1]
        if not packet or packet[0] not in (2, 3) or re.search(rb"\xdb(?![\xdc\xdd])", packet):
            continue
        yield packet[0], packet[1:].replace(b"\xdb\xdc", b"\xc0").replace(b"\xdb\xdd", b"\xdb")


async def station_messages(reader):
    async for command, frame in kiss_frames(reader):
        if command != 3:
            continue
        message = decode_frame(frame)
        if message:
            yield message


class Visits:
    def __init__(self, c):
        self.c = c
        self.dial = c["frequency"]
        self.index = 0
        self.arrived(self.dial)

    def arrived(self, dial, probe=None):
        self.probe = probe
        self.attempted = False
        self.confirming = None
        self.dial = dial
        self.away = probe is not None or dial != self.c["frequency"]
        wait = self.c["dwell"] if self.away else self.c["visit_interval"] + random.randint(-self.c["jitter"], self.c["jitter"])
        self.deadline = time.monotonic() + wait

    def target(self):
        if self.probe:
            return self.c["frequency"] if self.attempted else None
        if not self.c["scan"] or time.monotonic() < self.deadline:
            return None
        return self.c["frequency"] if self.away else self.c["calling"][self.index % len(self.c["calling"])]


class CPU:
    def __init__(self, pid):
        self.path = Path(f"/proc/{pid}/stat")
        self.previous = None

    def percent(self):
        try:
            fields = self.path.read_text().rsplit(")", 1)[1].split()
            ticks = int(fields[11]) + int(fields[12])
        except (OSError, IndexError, ValueError):
            return None
        now = time.monotonic()
        prev, self.previous = self.previous, (now, ticks)
        if prev and now > prev[0]:
            return round(100 * (ticks - prev[1]) / os.sysconf("SC_CLK_TCK") / (now - prev[0]), 2)
        return None


def schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS announcements(id INTEGER PRIMARY KEY, ts INTEGER, call TEXT,
            received_hz INTEGER, advertised_hz INTEGER, grid TEXT, bandwidth INTEGER, snr_db REAL, source TEXT);
        CREATE INDEX IF NOT EXISTS announcement_peer ON announcements(call,ts);
        CREATE TABLE IF NOT EXISTS gateway_heard(call TEXT, service INTEGER, id INTEGER, ts INTEGER, received_hz INTEGER,
            advertised_hz INTEGER, grid TEXT, bandwidth INTEGER, snr_db REAL, source TEXT, PRIMARY KEY(call,service));
        CREATE TABLE IF NOT EXISTS measurements(id INTEGER PRIMARY KEY, ts INTEGER, kind TEXT, dial INTEGER, detail TEXT);
    """)


def note(station, kind, dial, **detail):
    with station.database() as db:
        db.execute("INSERT INTO measurements(ts,kind,dial,detail) VALUES(?,?,?,?)",
                   (int(time.time()), kind, dial, json.dumps(detail, allow_nan=False)))
        db.execute("DELETE FROM measurements WHERE id <= (SELECT max(id)-600 FROM measurements)")


def record(station, dial, values, snr, source):
    call, freq, grid, bw = values
    now = int(time.time())
    with station.database() as db:
        # A single frame reaches the control and broadcast sockets in either order.
        row = db.execute("""SELECT id,source FROM announcements WHERE call=? AND received_hz=?
            AND advertised_hz IS ? AND grid IS ? AND bandwidth IS ? AND ts>=? ORDER BY id DESC LIMIT 1""",
            (call, dial, freq, grid, bw, now - 2)).fetchone()
        if row and row["source"] != source and row["source"] != "KISS+MONITOR":
            db.execute("UPDATE announcements SET snr_db=coalesce(?,snr_db),source='KISS+MONITOR' WHERE id=?", (snr, row["id"]))
            ident = row["id"]
        else:
            inserted = db.execute("""INSERT INTO announcements(ts,call,received_hz,advertised_hz,grid,bandwidth,snr_db,source)
                VALUES(?,?,?,?,?,?,?,?)""", (now, call, dial, freq, grid, bw, snr, source))
            db.execute("DELETE FROM announcements WHERE id <= (SELECT max(id)-400 FROM announcements)")
            ident = inserted.lastrowid
        db.execute("""INSERT OR REPLACE INTO gateway_heard SELECT call,coalesce(advertised_hz,0),id,ts,received_hz,
            advertised_hz,grid,bandwidth,snr_db,source FROM announcements WHERE id=?""", (ident,))
        db.execute("DELETE FROM gateway_heard WHERE rowid NOT IN (SELECT rowid FROM gateway_heard ORDER BY ts DESC,id DESC LIMIT 200)")
        return ident


def preceding(station, peer):
    with station.database() as db:
        row = db.execute("SELECT * FROM gateway_heard WHERE call=? AND ts BETWEEN ? AND ? ORDER BY id DESC LIMIT 1",
                         (peer, int(time.time()) - 86400, int(time.time()))).fetchone()
    return dict(row) if row else None


def heard_station(station, ident):
    with station.database() as db:
        row = db.execute("SELECT * FROM announcements WHERE id=? AND ts BETWEEN ? AND ?",
                         (ident, int(time.time()) - 86400, int(time.time()))).fetchone()
        if not row:
            row = db.execute("SELECT * FROM gateway_heard WHERE id=? AND ts BETWEEN ? AND ?",
                             (ident, int(time.time()) - 86400, int(time.time()))).fetchone()
    if not row or not row["advertised_hz"] or row["bandwidth"] not in (500, 2300, 2750):
        raise ValueError("Choose a gateway heard within 24 hours with an advertised dial and bandwidth.")
    return dict(row)


def utc(epoch):
    return dt.datetime.fromtimestamp(epoch, dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def report(station, export=False):
    limit = 600 if export else 25
    with station.database() as db:
        heard = [dict(r) for r in db.execute("SELECT * FROM announcements ORDER BY id DESC LIMIT ?", (limit,))]
        unique = [dict(r) for r in db.execute("SELECT * FROM gateway_heard ORDER BY ts DESC,id DESC LIMIT ?", (200 if export else 50,))]
        events = [dict(r) for r in db.execute("SELECT * FROM measurements ORDER BY id DESC LIMIT ?", (limit,))]
        for r in heard + events + unique:
            r["utc"] = utc(r["ts"])
        for r in events:
            r["detail"] = json.loads(r["detail"])
        result = dict(announcements=heard, gateways=unique, diagnostics=events)
        if export:
            contacts = [dict(r) for r in db.execute("SELECT * FROM contacts ORDER BY id DESC LIMIT 200")]
            for c in contacts:
                c["utc"] = utc(c["start"])
                c["stats"] = json.loads(c["stats"] or "{}")
            c = station.read()
            result.update(schema_version=1, generated_utc=utc(time.time()), contacts=contacts,
                          station={"call": c["callsign"], "grid": c["grid"], "service_hz": c["frequency"],
                                   "bandwidth": c["bandwidth"], "mode": c["mode"], "calling_hz": c["calling"],
                                   "rx_filter_hz": c["rx_filter_hz"], "detector": detector.settings(c)})
        return result
