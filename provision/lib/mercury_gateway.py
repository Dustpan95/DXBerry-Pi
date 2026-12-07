"""Operator profile, bounded station history and private Mercury service entry point."""
import contextlib
import datetime as dt
import fcntl
import json
import mmap
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import mercury_gateway_discovery as discovery
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


CALL = re.compile(r"(?=[A-Z0-9-]*[A-Z])(?=[A-Z0-9-]*[0-9])[A-Z0-9]{2,8}(?:-[0-9]{1,2})?")
GRID = re.compile(r"[A-R]{2}[0-9]{2}(?:[A-X]{2})?")
RADIO = re.compile(r"[a-z][a-z0-9]{0,11}")
MODES = ("USB", "PKTUSB", "DIGU")
DEFAULT = dict(revision=0, callsign="", grid="", frequency=0, mode="USB", bandwidth=500,
               timezone="UTC", start="", end="", answer=False, beacon=False, interval=900,
               bulletin="", posts=False, monitor=False, **discovery.DISCOVERY)


def defaults():
    return dict(DEFAULT, callsign=os.getenv("GW_CALL", ""), grid=os.getenv("GW_GRID", "").upper())


def supports_beacon(binary=None):
    # The four INI parser keys first shipped together in upstream PR 733.
    # Backports and developmental builds cannot be distinguished by dpkg version.
    binary = binary or shutil.which("mercury")
    if not binary:
        return False
    try:
        with open(binary, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as image:
            return all(image.find(key) >= 0 for key in (b"beacon:enable\0", b"beacon:interval_s\0",
                       b"beacon:grid\0", b"beacon:frequency_hz\0"))
    except (OSError, ValueError):
        return False


def validate(c, beacon_capable, ptt):
    if not isinstance(c, dict) or c.keys() != DEFAULT.keys():
        raise ValueError("Invalid gateway settings. Reload the page.")
    for k, v in DEFAULT.items():
        if type(c[k]) is not type(v):
            raise ValueError("Invalid value for " + k)
    call, grid = c["callsign"].upper().strip(), c["grid"].upper().strip()
    if not CALL.fullmatch(call) or len(call) > 9 or call in ("N0CALL", "NOCALL"):
        raise ValueError("Enter your station callsign (up to nine characters).")
    if not GRID.fullmatch(grid):
        raise ValueError("Enter a four- or six-character Maidenhead locator.")
    if not 1 <= c["frequency"] <= 99999999999 or c["mode"] not in MODES or c["bandwidth"] not in (500, 2300, 2750):
        raise ValueError("Choose a dial frequency in Hz, sideband and supported modem bandwidth.")
    try:
        ZoneInfo(c["timezone"])
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Select an IANA time zone.") from None
    if c["start"] or c["end"]:
        if not all(re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", c[k]) for k in ("start", "end")) or c["start"] == c["end"]:
            raise ValueError("Enter a distinct daily opening and closing time, or leave both blank.")
    discovery.validate_plan(c, ptt)
    if c["answer"] and not ptt:
        raise ValueError("Automatic replies require radio-controlled PTT. Configure CAT, CM108 or GPIO PTT first.")
    if c["beacon"] and not (c["answer"] and beacon_capable):
        raise ValueError("Beaconing requires inbound service and a modem with upstream gateway beacon support.")
    if not 120 <= c["interval"] <= 3600:
        raise ValueError("The beacon interval must be between 120 and 3600 seconds.")
    if len(c["bulletin"]) > 480 or not re.fullmatch(r"[ -~\n]*", c["bulletin"]):
        raise ValueError("Keep the public bulletin to 480 printable ASCII characters.")
    return dict(c, callsign=call, grid=grid)


def in_schedule(c, now=None):
    if not c["start"]:
        return True
    clock = (now or dt.datetime.now(dt.timezone.utc)).astimezone(ZoneInfo(c["timezone"])).strftime("%H:%M")
    start, end = c["start"], c["end"]
    return start <= clock < end if start < end else clock >= start or clock < end


def atomic(path, data):
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, allow_nan=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


class Station:
    def __init__(self, radio, base=None, run=None):
        if not RADIO.fullmatch(radio):
            raise ValueError("Invalid radio name.")
        self.radio = radio
        self.home = (base or Path.home() / ".local/share/dxberry-gateway") / radio
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.config = self.home / "profile.json"
        self.runtime = (run or Path("/run/dxberry/sessions")) / ("mercurygw-" + radio + ".d")
        self.live = self.runtime / "gateway.json"

    def read(self):
        try:
            return {**discovery.DISCOVERY, **json.loads(self.config.read_text())}
        except FileNotFoundError:
            return defaults()

    def save(self, config, beacon_capable, ptt):
        with (self.home / "settings.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if isinstance(config, dict):
                current = self.read()
                config = {**{k: current[k] for k in discovery.DISCOVERY}, **config}
            config = validate(config, beacon_capable, ptt)
            if config["revision"] != self.read()["revision"]:
                raise ValueError("Settings changed in another window. Reload before saving.")
            config["revision"] += 1
            atomic(self.config, config)
            return config

    @contextlib.contextmanager
    def database(self):
        with contextlib.closing(sqlite3.connect(self.home / "history.db", timeout=4)) as db, db:
            db.row_factory = sqlite3.Row
            db.executescript("""
                CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY, start INTEGER, end INTEGER,
                    peer TEXT, frequency INTEGER, bandwidth INTEGER, result TEXT, stats TEXT);
                CREATE TABLE IF NOT EXISTS heard(call TEXT, frequency INTEGER, grid TEXT, bw INTEGER,
                    snr REAL, seen INTEGER, PRIMARY KEY(call,frequency));
                CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, call TEXT, body TEXT);
            """)
            discovery.schema(db)
            yield db

    def report(self):
        try:
            live = json.loads(self.live.read_text())
            if time.time() - live["updated"] > 20:
                live["state"] = "No current modem report"
        except (OSError, KeyError, ValueError):
            live = {"state": "Stopped"}
        with self.database() as db:
            history = [dict(r) for r in db.execute("SELECT * FROM contacts ORDER BY id DESC LIMIT 50")]
            for row in history:
                row["stats"] = json.loads(row["stats"] or "{}")
            heard = [dict(r) for r in db.execute("SELECT * FROM heard ORDER BY seen DESC LIMIT 50")]
            posts = [dict(r) for r in db.execute("SELECT * FROM posts ORDER BY id DESC LIMIT 30")]
        return dict(profile=self.read(), live=live, history=history, heard=heard, posts=posts, **discovery.report(self),
                    beacon_supported=supports_beacon(), owner=os.getenv("GW_OWNER", ""))


def main(args):
    if len(args) != 3:
        raise ValueError("Expected an action and radio.")
    action, radio = args[1:]
    station = Station(radio)
    if action == "bridge":
        from mercury_gateway_bridge import bridge
        bridge(station)
        return
    if action == "serve":
        from mercury_gateway_host import serve
        serve(station)
        return
    ptt = os.getenv("GW_PTT") == "true"
    if action == "get":
        result = station.report()
    elif action == "export":
        result = discovery.report(station, export=True)
    elif action == "probe":
        raw = sys.stdin.buffer.read(80)
        data = json.loads(raw)
        if not isinstance(data, dict) or type(data.get("id")) is not int or not 0 < data["id"] < 2**63:
            raise ValueError("Choose a received announcement.")
        observation = discovery.heard_station(station, data["id"])
        c = station.read()
        live = station.report()["live"]
        if not (c["probes"] and ptt and os.getenv("GW_OWNER") == "mercurygw" and in_schedule(c)
                and observation["call"] != c["callsign"] and discovery.WIRE_CALL.fullmatch(observation["call"])
                and live.get("can_probe") and time.time() - live.get("updated", 0) < 5):
            raise ValueError("Enable operator-directed tests and wait for an idle home channel.")
        atomic(station.runtime / "probe-request", dict(id=observation["id"], revision=c["revision"],
               visit=live["visit"], expires=time.monotonic() + 5))
        result = {"requested": True}
    elif action == "announce":
        profile = station.read()
        live = station.report()["live"]
        if not (ptt and os.getenv("GW_OWNER") == "mercurygw" and profile["scan"]
                and profile["announcements"] == "manual" and live.get("can_announce")
                and time.time() - live.get("updated", 0) < 4 and in_schedule(profile)):
            raise ValueError("Wait for a clear, eligible manual discovery visit.")
        atomic(station.runtime / "request", dict(dial=live["dial"], revision=profile["revision"],
               visit=live["visit"], expires=time.monotonic() + 5))
        result = {"requested": True}
    elif action == "set":
        raw = sys.stdin.buffer.read(8193)
        if len(raw) > 8192:
            raise ValueError("Settings are too large.")
        result = station.save(json.loads(raw), supports_beacon(), ptt)
    elif action == "check":
        validate(station.read(), supports_beacon(), ptt)
        result = {"ok": True}
    else:
        raise ValueError("Unknown action.")
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    try:
        main(sys.argv)
    except (ValueError, OSError, sqlite3.Error) as error:
        sys.exit(str(error))
