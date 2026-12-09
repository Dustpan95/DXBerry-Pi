"""Station-owned RTTY messages, QSO macros and UTC bulletin archive."""
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from xmlrpc.client import Fault, ServerProxy

from fldigi_desk import LocalTransport
import fldigi_profiles as profiles

DEFAULTS = {
    "CQ": "CQ CQ DE {MYCALL} {MYCALL} K",
    "Answer": "{CALL} DE {MYCALL} KN",
    "Report": "{CALL} DE {MYCALL} UR RST {RST} {RST} KN",
    "Sign off": "{CALL} DE {MYCALL} TNX FER QSO 73 SK",
}
BULLETIN_MODES = {"RTTY", "NAVTEX", "SITORB"}
TEXT = re.compile(r"[A-Z0-9 .,?/'=():+!&$;\-\n]{1,200}")


def database(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(folder / "operator.db", timeout=5)
    db.row_factory = sqlite3.Row
    db.executescript("""
      CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, text TEXT NOT NULL, status TEXT NOT NULL, utc INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS bulletins (id INTEGER PRIMARY KEY, utc INTEGER NOT NULL, mode TEXT NOT NULL,
                                            frequency INTEGER NOT NULL, body TEXT NOT NULL);
    """)
    return db


def get(db, key, default):
    row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def setting(db, key, value):
    with db:
        db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key,json.dumps(value)))


def schedule(value):
    if not isinstance(value, dict) or set(value) != {"enabled","mode","start","end"} or type(value["enabled"]) is not bool or value["mode"] not in BULLETIN_MODES:
        raise ValueError("Choose a receive mode and UTC window.")
    for key in ("start","end"):
        if not isinstance(value[key],str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value[key]):
            raise ValueError("Enter UTC in 24-hour HH:MM format.")
    return value


def due(cfg, now):
    current = now.strftime("%H:%M")
    start, end = cfg["start"], cfg["end"]
    return cfg["enabled"] and (start == end or (start <= current < end if start < end else current >= start or current < end))


def macros(values):
    if not isinstance(values,dict) or set(values) != set(DEFAULTS):
        raise ValueError("Save all four RTTY macros.")
    for value in values.values():
        if not isinstance(value,str):
            raise ValueError("Invalid macro.")
        text = re.sub(r"\{(MYCALL|CALL|RST)\}", "X", value)
        if not TEXT.fullmatch(text):
            raise ValueError("Use uppercase radio text and the tokens {MYCALL}, {CALL} or {RST}.")
    return values


def dispatch(db, action, data, rpc=None, tx=False, profile_path=None):
    default_schedule = dict(enabled=False, mode="RTTY", start="00:00", end="00:00")
    if action == "get":
        return dict(macros=get(db,"macros",DEFAULTS), schedule=get(db,"schedule",default_schedule),
                    mycall=os.getenv("DXB_MY_CALL", ""), tx=tx,
                    presets=get(db,"presets",{"Amateur RTTY":dict(baud=45.45,shift=170,stop=1.5)}),
                    savedProfile=profiles.read_profile(profile_path) if profile_path else {},
                    pendingProfile=get(db,"pendingProfile",None),
                    options={key: choices for key,(_,choices) in profiles.FIELDS.items()},
                    fax=get(db,"fax",dict(enabled=False,start="00:00",end="00:30",center=8503900)),
                    faxStatus=get(db,"faxStatus","No scheduled chart capture yet."))
    if action == "profile":
        values = profiles.preset_values(data)
        db.execute("BEGIN IMMEDIATE")
        presets = get(db,"presets",{"Amateur RTTY":dict(baud=45.45,shift=170,stop=1.5)})
        if len(presets) >= 32 and data["name"] not in presets:
            raise ValueError("This radio already has 32 named profiles.")
        presets[data["name"]] = values
        with db:
            for key,value in (("presets",presets),("pendingProfile",data)):
                db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)",(key,json.dumps(value)))
        return {"status":"Profile saved for the next fldigi start."}
    if action == "fax":
        setting(db,"fax",profiles.fax_settings(data))
        return {"status":"Daily weatherfax receive window saved."}
    if action == "startup-profile":
        db.execute("BEGIN IMMEDIATE")
        chosen = get(db,"pendingProfile",None)
        if chosen:
            profiles.apply_profile(profile_path, profiles.preset_values(chosen))
            setting(db,"pendingProfile",None)
        return {"applied": bool(chosen)}
    if action == "macros":
        setting(db,"macros",macros(data))
        return {"saved":True}
    if action == "schedule":
        setting(db,"schedule",schedule(data))
        return {"saved":True}
    if action == "bulletins":
        query = data.get("search", "")
        if not isinstance(query,str) or len(query)>80:
            raise ValueError("Limit the search to 80 characters.")
        return {"entries":[dict(row) for row in db.execute("SELECT * FROM bulletins WHERE instr(upper(body),upper(?))>0 ORDER BY id DESC LIMIT 40", (query,))]}
    if action == "stop":
        rpc.main.abort()
        rpc.main.rx()
        return {"status":"Return to RX requested."}
    if action != "send":
        raise ValueError("Unknown RTTY operation.")
    msg, key = data.get("text"), data.get("id")
    if not isinstance(key,str) or not re.fullmatch(r"[a-f0-9]{32}",key) or not isinstance(msg,str) or not TEXT.fullmatch(msg) or not msg.strip():
        raise ValueError("Use 1–200 uppercase radio characters. Expand the callsign tokens before sending.")
    previous = db.execute("SELECT text,status FROM requests WHERE id=?",(key,)).fetchone()
    if previous:
        if previous["text"] != msg:
            raise ValueError("This send reference already belongs to another message.")
        return {"status":previous["status"]}
    if not tx or rpc.main.get_trx_state() != "RX" or rpc.modem.get_name() != "RTTY":
        raise ValueError("Select RTTY on the assigned radio and confirm its PTT configuration.")
    if due(get(db,"schedule",default_schedule),datetime.now(timezone.utc)):
        raise ValueError("The bulletin receive window is active.")
    # Commit the request before the first modem write. A reconnect cannot replay an uncertain transmit.
    with db:
        db.execute("INSERT INTO requests VALUES (?,?,?,?)",(key,msg,"Submitted to fldigi. Check radio state before another send.",int(time.time())))
        db.execute("DELETE FROM requests WHERE utc < ?",(int(time.time())-30*86400,))
    # fldigi's bounded XML transmit queue emits its end-of-transmission character when drained.
    # It has priority over the desktop's independent compose buffer.
    rpc.text.add_tx_queu(msg + "\n")
    rpc.main.tx()
    return {"status":"Message handed to fldigi. The modem returns to RX when the queue drains."}


def monitor(rpc, db):
    previous = None
    while True:
        try:
            address = os.getenv("RIGCTLD","")
            if get(db,"faxTrip",None) or (get(db,"fax",{}) or {}).get("enabled"):
                try:
                    match = re.fullmatch(r"127[.]0[.]0[.]1:([0-9]{1,5})",address)
                    if not match:
                        raise ValueError("Waiting for a configured CAT connection.")
                    profiles.fax_tick(db,rpc,datetime.now(timezone.utc),("127.0.0.1",int(match[1])))
                except (Fault,OSError,ValueError) as exc:
                    if get(db,"faxStatus","") != str(exc):
                        setting(db,"faxStatus",str(exc))
            cfg = get(db,"schedule",None)
            now = datetime.now(timezone.utc)
            if cfg and due(cfg,now) and rpc.main.get_trx_state()=="RX" and rpc.modem.get_name()==cfg["mode"]:
                length = rpc.text.get_rx_length()
                dial = int(rpc.main.get_frequency())
                state = (cfg["mode"],dial)
                if previous and previous[0]==state and length > previous[1]:
                    size = min(length-previous[1],2048)
                    body = rpc.text.get_rx(length-size,size).decode("utf-8","replace")
                    with db:
                        last = db.execute("SELECT * FROM bulletins ORDER BY id DESC LIMIT 1").fetchone()
                        if last and last["mode"]==cfg["mode"] and last["frequency"]==dial and now.timestamp()-last["utc"]<60 and len(last["body"])+len(body)<=4096:
                            db.execute("UPDATE bulletins SET body=body||?,utc=? WHERE id=?", (body,int(now.timestamp()),last["id"]))
                        else:
                            db.execute("INSERT INTO bulletins(utc,mode,frequency,body) VALUES(?,?,?,?)",(int(now.timestamp()),cfg["mode"],dial,body))
                            db.execute("DELETE FROM bulletins WHERE id <= (SELECT MAX(id)-1000 FROM bulletins)")
                previous = (state,length)
            else:
                previous = None
        except (Fault,OSError,ValueError):
            previous = None
        time.sleep(3)


def main():
    action,radio = sys.argv[1:3]
    port = int(sys.argv[3]) if len(sys.argv)>3 else 7362+int(os.environ["INDEX"])
    directory = Path.home()/".local/share/dxberry-fldigi"/radio
    os.umask(0o077)
    with closing(database(directory)) as db, ServerProxy(f"http://127.0.0.1:{port}/RPC2", use_builtin_types=True,
                       transport=LocalTransport(use_builtin_types=True)) as rpc:
        if action == "monitor":
            monitor(rpc,db)
        else:
            raw = sys.stdin.buffer.read(4097)
            if len(raw)>4096:
                raise ValueError("Request too large.")
            print(json.dumps(dispatch(db,action,json.loads(raw or b"{}"),rpc,os.getenv("DXB_TX")=="true",Path.home()/(".fldigi-"+radio)/"fldigi_def.xml")))


if __name__ == "__main__":
    try:
        main()
    except (ValueError,OSError,Fault,sqlite3.Error) as e:
        sys.exit(str(e))
