"""Station-local schedules and MQTT 5 commands for one registered radio."""
import contextlib
from datetime import date, datetime
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import socket
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

STATE = Path(os.environ.get("DXB_STATE_DIR", "/var/lib/dxberry"))
STARTUP_CAPABILITY = Path("/opt/wsjtz/share/wsjtx/startup-modes")
PROFILE_CAPABILITY = STARTUP_CAPABILITY.with_name("operating-profile")
DIGITAL_MODES = ("FT8", "FT4", "FT2", "Q65", "MSK144", "JT4", "JT9", "JT65", "WSPR")
BANDS = "2200m 630m 160m 80m 60m 40m 30m 20m 17m 15m 12m 10m 6m 4m 2m 1.25m 70cm 33cm 23cm".split()
LEVELS = {"RFPOWER": "RF output power", "RF": "RF gain", "AF": "AF gain", "SQL": "Squelch"}
DB_LEVELS = {"PREAMP": ("Preamp", "RF preamplifier"), "ATT": ("Attenuator", "RF attenuator")}
STARTUP_MODES = ("manual", "auto-call", "auto-cq")
RADIO = "/opt/dxberry/bin/dxberry-radio"
ACTIONS = {"start", "stop", "power_on_start", "stop_power_off", "radio_on", "radio_off"}
CLOCK = r"(?:[01]\d|2[0-3]):[0-5]\d"
ID = r"[A-Za-z0-9_-]{1,64}"


def defaults():
    try:
        tz = str(Path("/etc/localtime").resolve().relative_to("/usr/share/zoneinfo"))
    except ValueError:
        tz = "UTC"
    return dict(revision=0, startup_mode="manual", digital_mode="", band="", levels={}, timezone=tz, start="", stop="", start_date="", stop_date="",
                power_on=False, power_off=False, mqtt=False, mqtt_program=True, mqtt_power=False, host="", port=8883, tls=True,
                username="", password="", prefix="dxberry/" + socket.gethostname())


def checked(data, old):
    if not isinstance(data, dict) or data.keys() - old.keys():
        raise ValueError("Unknown automation settings")
    if data.get("revision") != old["revision"]:
        raise ValueError("Settings changed. Reload before saving again.")
    cfg = {**old, **data}
    for key in old:
        if type(cfg[key]) is not type(old[key]):
            raise ValueError("Invalid value for " + key)
        if isinstance(cfg[key], str) and (len(cfg[key]) > 256 or any(ord(c) < 32 for c in cfg[key])):
            raise ValueError("Invalid characters or length for " + key)
    try:
        ZoneInfo(cfg["timezone"])
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Choose an IANA time zone such as America/Chicago")
    if cfg["startup_mode"] not in STARTUP_MODES:
        raise ValueError("Choose Manual, Auto Call or Auto CQ")
    if cfg["digital_mode"] not in ("", *DIGITAL_MODES) or cfg["band"] not in ("", *BANDS):
        raise ValueError("Choose a listed digital mode and band")
    for key, value in cfg["levels"].items():
        if key not in (*LEVELS, *DB_LEVELS) or type(value) is not int or not 0 <= value <= 100:
            raise ValueError("Choose a supported radio level and whole-number value")
    for event in ("start", "stop"):
        if cfg[event] and not re.fullmatch(CLOCK, cfg[event]):
            raise ValueError("Enter a 24-hour time for " + event)
        day = cfg[event + "_date"]
        if day and (not cfg[event] or date.fromisoformat(day).isoformat() != day):
            raise ValueError("A one-time date needs a time in the same row")
    if cfg["start"] and cfg["start"] == cfg["stop"] and (
            not cfg["start_date"] or not cfg["stop_date"] or cfg["start_date"] == cfg["stop_date"]):
        raise ValueError("Overlapping start and stop timers need different times")
    if not 1 <= cfg["port"] <= 65535 or not re.fullmatch(r"[\w./-]{1,128}", cfg["prefix"], re.ASCII):
        raise ValueError("Check the broker port and topic prefix")
    if any(not level for level in cfg["prefix"].split("/")):
        raise ValueError("Use nonempty topic levels")
    if cfg["host"] and not re.fullmatch(r"[A-Za-z0-9:.%-]{1,253}", cfg["host"]):
        raise ValueError("Enter a hostname or IP address without a URL scheme")
    if cfg["mqtt"] and not (cfg["mqtt_program"] or cfg["mqtt_power"]):
        raise ValueError("Allow at least one MQTT action or turn MQTT off")
    if cfg["mqtt"] and not cfg["host"]:
        raise ValueError("Enter the MQTT broker address")
    if old["password"] and "password" not in data and any(cfg[k] != old[k] for k in ("host", "port", "tls", "username")):
        raise ValueError("Re-enter or clear the saved password when changing the broker connection")
    if cfg["password"] and not cfg["username"]:
        raise ValueError("Enter the broker username or clear the password")
    cfg["revision"] += 1
    return cfg


@contextlib.contextmanager
def database(radio):
    path = STATE / "automation"
    path.mkdir(mode=0o700, exist_ok=True)
    with contextlib.closing(sqlite3.connect(path / (radio + ".db"), timeout=5)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, stamp INTEGER, result TEXT)")
            yield db


def get(db, key, fallback=None):
    row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else fallback


def put(db, key, data):
    db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(data)))


def configuration(db):
    return {**defaults(), **get(db, "config", {})}


def require_startup_mode(mode):
    if mode not in STARTUP_MODES:
        raise ValueError("Invalid WSJT-Z startup mode")
    if mode != "manual" and (not STARTUP_CAPABILITY.is_file() or
                             mode not in STARTUP_CAPABILITY.read_text().splitlines()):
        raise ValueError("Update WSJT-Z from Programs to use Auto Call or Auto CQ at startup")
    return mode


def radio_levels(record):
    rig = record.get("rig") or {}
    if not record.get("cat") or rig.get("control", "hamlib") != "hamlib" or rig.get("model", 1) == 1:
        return {}
    try:
        out = subprocess.run(["rigctl", "-m", str(rig["model"]), "-u"], capture_output=True,
                             text=True, timeout=4, check=True, env={**os.environ, "LC_ALL": "C"}).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    lines = dict(line.split(": ", 1) for line in out.splitlines() if line.startswith(("Set level: ", "Get level: ")))
    caps = {}
    for key, label in LEVELS.items():
        pattern = rf"(?:^| ){key}\(([0-9.]+)\.\.([0-9.]+)/[0-9.]+\)"
        limits = re.search(pattern, lines.get("Set level", ""))
        if limits and re.search(pattern, lines.get("Get level", "")):
            low, high = map(float, limits.groups())
            if 0 <= low < high <= 1:
                caps[key] = dict(label=label, min=round(low * 100), max=round(high * 100))
    if PROFILE_CAPABILITY.with_name("db-levels").is_file():
        for key, (header, label) in DB_LEVELS.items():
            row = re.search(rf"^{header}:([^\n]*)", out, re.MULTILINE)
            if row and all(re.search(rf"\b{key}\(", lines.get(side, "")) for side in ("Get level", "Set level")):
                stages = sorted({0, *(int(n) for n in re.findall(r"(\d+)dB", row[1]))})
                if len(stages) > 1:
                    caps[key] = dict(label=label, min=0, max=max(stages), choices=stages, unit="dB")
    return caps


def check_profile(cfg, caps):
    if (cfg["digital_mode"] or cfg["band"] or cfg["levels"]) and not PROFILE_CAPABILITY.is_file():
        raise ValueError("Update WSJT-Z from Programs to use a startup operating profile")
    for key, value in cfg["levels"].items():
        if (key not in caps or not caps[key]["min"] <= value <= caps[key]["max"] or
                ("choices" in caps[key] and value not in caps[key]["choices"])):
            raise ValueError("Unsupported radio level or percentage for " + key)


def public(radio):
    record = json.loads((STATE / "radios.json").read_text())["radios"].get(radio)
    if record is None:
        raise ValueError("Radio is no longer registered")
    with database(radio) as db:
        cfg = configuration(db)
        saved = bool(cfg.pop("password"))
        return dict(config=cfg, password_saved=saved, owner=record.get("owner"),
                    profile_supported=PROFILE_CAPABILITY.is_file(), digital_modes=DIGITAL_MODES, bands=BANDS,
                    level_controls=radio_levels(record), startup_supported=STARTUP_CAPABILITY.is_file(),
                    power_capable=bool(record.get("cat") and record["rig"]["model"] in (1035, 1036) and
                                       record["rig"].get("control", "hamlib") == "hamlib"),
                    zones=sorted(available_timezones()), topic=cfg["prefix"] + "/" + radio, broker=get(db, "broker", "Off"),
                    last=get(db, "last"))


def save(radio, data):
    view = public(radio)
    with database(radio) as db:
        db.execute("BEGIN IMMEDIATE")
        cfg = checked(data, configuration(db))
        check_profile(cfg, view["level_controls"])
        if "startup_mode" in data:
            require_startup_mode(cfg["startup_mode"])
        if not view["power_capable"] and ((cfg["power_on"] and cfg["start"]) or (cfg["power_off"] and cfg["stop"])):
            raise ValueError("This radio has no supported USB power control")
        put(db, "config", cfg)
    # Workers notice revisions without interrupting an action already in progress.
    subprocess.run(["systemctl", "enable", "--now", "dxberry-automation@" + radio + ".service"],
                   stdout=subprocess.DEVNULL, check=True, timeout=25)
    return public(radio)


def due(cfg, now):
    for event, switch, combined in (("start", "power_on", "power_on_start"), ("stop", "power_off", "stop_power_off")):
        day, minute = now.date().isoformat(), now.strftime("%H:%M")
        if cfg[event] == minute and cfg[event + "_date"] in ("", day):
            yield "timer/" + event + "/" + day + "/" + minute, combined if cfg[switch] else event


def parse_message(payload):
    if len(payload) > 512:
        raise ValueError("Command exceeds 512 bytes")
    data = json.loads(payload)
    if not isinstance(data, dict) or set(data) != {"id", "action"}:
        raise ValueError("Use a JSON object with id and action")
    if not isinstance(data["id"], str) or not re.fullmatch(ID, data["id"]):
        raise ValueError("Use a unique alphanumeric command ID")
    if not isinstance(data["action"], str) or data["action"] not in ACTIONS:
        raise ValueError("Unknown action")
    return data["id"], data["action"]


def execute(radio, event_id, action, revision):
    now = int(time.time())
    result = dict(id=event_id.split("/", 1)[-1], action=action, source=event_id.split("/")[0], time=now)
    with database(radio) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT result FROM events WHERE id=?", (event_id,)).fetchone()
        if row:
            return json.loads(row[0]) if row[0] else dict(result, ok=False, message="Previous attempt has no confirmed result")
        if get(db, "config", {}).get("revision") != revision:
            return dict(result, ok=False, message="Settings changed before execution")
        db.execute("DELETE FROM events WHERE stamp < ?", (now - 7*86400,))
        # Commit before changing hardware. A crash cannot replay the same command.
        db.execute("INSERT INTO events VALUES (?,?,NULL)", (event_id, now))
    try:
        proc = subprocess.run([RADIO, "automate", radio, action, "--json"], capture_output=True,
                              text=True, timeout=180, env={**os.environ, "DXB_RADIO_LOCK_WAIT": "5"})
        result.update(ok=proc.returncode == 0, message="Completed" if proc.returncode == 0 else
                      (proc.stderr.strip().splitlines() or ["Station command failed"])[-1][:240])
    except (OSError, subprocess.SubprocessError) as error:
        result.update(ok=False, message=str(error))
    with database(radio) as db:
        db.execute("UPDATE events SET result=? WHERE id=?", (json.dumps(result), event_id))
        put(db, "last", result)
    return result


def broker(radio, cfg, jobs):
    import paho.mqtt.client as mqtt
    base = cfg["prefix"] + "/" + radio
    ident = Path("/etc/machine-id")
    station_id = ident.read_text().strip() if ident.is_file() else socket.gethostname()
    key = hashlib.sha256((station_id + "/" + radio).encode()).hexdigest()[:20]
    client = mqtt.Client(client_id="dxb-" + key, protocol=mqtt.MQTTv5)

    if cfg["tls"]:
        client.tls_set_context(ssl.create_default_context())
    if cfg["username"]:
        client.username_pw_set(cfg["username"], cfg["password"])

    def status(value):
        with database(radio) as db:
            if get(db, "config", {}).get("revision") == cfg["revision"]:
                put(db, "broker", value)

    def reply(data):
        client.publish(base + "/result", json.dumps(data), qos=1, retain=False)

    def connected(client, userdata, flags, code, properties=None):
        if code == 0:
            client.subscribe(base + "/command", options=mqtt.SubscribeOptions(qos=1, retainAsPublished=True, retainHandling=2))
        else:
            status("Broker refused the connection")

    def subscribed(client, userdata, mid, codes, properties=None):
        status("Connected" if codes and not any(getattr(c, "is_failure", False) for c in codes) else "Subscription refused")

    def message(client, userdata, msg):
        if msg.retain or msg.topic != base + "/command":
            return
        try:
            ident, action = parse_message(msg.payload)
            needs_program = action not in ("radio_on", "radio_off")
            needs_power = action not in ("start", "stop")
            if (needs_program and not cfg["mqtt_program"]) or (needs_power and not cfg["mqtt_power"]):
                reply(dict(id=ident, action=action, ok=False, message="Action disabled in MQTT settings"))
                return
            jobs.put_nowait(("mqtt/" + ident, action, cfg["revision"], time.monotonic(), reply))
        except (ValueError, UnicodeError, RecursionError) as error:
            reply(dict(ok=False, message=str(error)))
        except queue.Full:
            reply(dict(id=ident, ok=False, message="Station command queue is full"))

    client.on_connect, client.on_message, client.on_subscribe = connected, message, subscribed
    client.on_disconnect = lambda *args: status("Disconnected")
    client.on_connect_fail = lambda *args: status("Cannot reach broker")
    client.reconnect_delay_set(1, 30)
    status("Connecting")
    client.connect_async(cfg["host"], cfg["port"], keepalive=30)
    client.loop_start()
    return client


def serve(radio):
    jobs = queue.Queue(maxsize=32)

    def dispatch():
        while True:
            event, action, revision, stamp, reply = jobs.get()
            try:
                if time.monotonic() - stamp > 90:
                    result = dict(id=event.split("/", 1)[-1], ok=False, message="Command expired in the queue")
                else:
                    result = execute(radio, event, action, revision)
                if reply:
                    reply(result)
            except (OSError, ValueError, sqlite3.Error) as error:
                print(str(error), file=sys.stderr, flush=True)

    threading.Thread(target=dispatch, daemon=True).start()
    client, revision, seen = None, None, None
    while True:
        with database(radio) as db:
            cfg = configuration(db)
        if cfg["revision"] != revision:
            if client:
                client.disconnect()
                client.loop_stop()
                client = None
            revision = cfg["revision"]
            try:
                if cfg["mqtt"]:
                    client = broker(radio, cfg, jobs)
                else:
                    with database(radio) as db:
                        put(db, "broker", "Off")
            except (ImportError, OSError, ValueError) as error:
                with database(radio) as db:
                    put(db, "broker", "MQTT unavailable: " + str(error))
        now = datetime.now(ZoneInfo(cfg["timezone"]))
        slot = (now.date(), now.hour, now.minute, revision)
        if slot != seen:
            for ident, action in due(cfg, now):
                try:
                    jobs.put_nowait((ident, action, revision, time.monotonic(), None))
                except queue.Full:
                    break
            else:
                seen = slot
        time.sleep(1)


def main():
    args = sys.argv[1:]
    if len(args) not in (2, 3) or not re.fullmatch(r"[a-z][a-z0-9]{0,11}", args[1]):
        raise ValueError("Expected get, set or serve and a radio name")
    cmd, radio = args[:2]
    if args == ["serve", radio]:
        serve(radio)
    elif args == ["launch-profile", radio]:
        with database(radio) as db:
            cfg = configuration(db)
        record = json.loads((STATE / "radios.json").read_text())["radios"][radio]
        check_profile(cfg, radio_levels(record) if cfg["levels"] else {})
        print("WSJTZ_STARTUP_MODE=" + require_startup_mode(cfg["startup_mode"]))
        print("WSJTZ_DIGITAL_MODE=" + cfg["digital_mode"])
        print("WSJTZ_BAND=" + cfg["band"])
        print("WSJTZ_LEVELS=" + ",".join(f"{k}={v}" for k, v in cfg["levels"].items()))
    elif args == ["startup-mode", radio]:
        with database(radio) as db:
            print(require_startup_mode(configuration(db)["startup_mode"]))
    elif args == ["get", radio, "--json"]:
        print(json.dumps(public(radio)))
    elif args == ["set", radio, "--json"]:
        print(json.dumps(save(radio, json.loads(sys.stdin.read(8193)))))
    else:
        raise ValueError("Invalid automation command")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as error:
        sys.exit(str(error))

