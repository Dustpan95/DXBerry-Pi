"""Operator-authorized station assignments and daily mail exchanges."""
from contextlib import closing
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

BIN = Path(__file__).resolve().parents[1] / "bin"
RADIO = re.compile(r"[a-z][a-z0-9]{0,11}")
CALL = re.compile(r"(?=.*[A-Z])(?=.*[0-9])[A-Z0-9]{2,7}(?:-[0-9]{1,2})?")
CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")


def command(name, *args, data=None):
    result = subprocess.run([BIN / ("dxberry-"+name), *args], input=json.dumps(data) if data is not None else "",
                            capture_output=True, text=True, timeout=150)
    if result.returncode:
        raise ValueError((result.stderr.strip() or "Station operation failed.")[-260:])
    return json.loads(result.stdout) if result.stdout.strip() else {}


def db_open(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript("""
      CREATE TABLE IF NOT EXISTS request (
        radio TEXT PRIMARY KEY, app TEXT NOT NULL, former TEXT NOT NULL, policy TEXT NOT NULL,
        expires INTEGER NOT NULL, state TEXT NOT NULL, epoch INTEGER NOT NULL, note TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS schedule (
        radio TEXT PRIMARY KEY, cfg TEXT NOT NULL, last TEXT NOT NULL, note TEXT NOT NULL);
    """)
    return db


def config(data):
    if not isinstance(data,dict) or set(data)!={"enabled","clock","zone","transport","peer","window"}:
        raise ValueError("Choose a schedule, time zone, transport and retry window.")
    if type(data["enabled"]) is not bool or not CLOCK.fullmatch(str(data["clock"])):
        raise ValueError("Use a 24-hour time.")
    try: ZoneInfo(data["zone"])
    except (ZoneInfoNotFoundError, ValueError, TypeError): raise ValueError("Unknown IANA time zone.") from None
    if data["transport"] not in ("internet","mail-p2p","mail-rms"):
        raise ValueError("Choose Internet, Mercury RMS or Mercury peer mail.")
    if data["transport"]!="internet" and not CALL.fullmatch(str(data["peer"])):
        raise ValueError("Enter the gateway or peer callsign with SSID.")
    if type(data["window"]) is not int or not 1<=data["window"]<=120:
        raise ValueError("Use a retry window from 1 to 120 minutes.")
    return data


def due_date(cfg,now):
    from datetime import timedelta
    local = datetime.fromtimestamp(now,ZoneInfo(cfg["zone"]))
    hh,mm=map(int,cfg["clock"].split(":"))
    for date in (local.date(),local.date()-timedelta(days=1)):
        target=datetime(date.year,date.month,date.day,hh,mm,tzinfo=local.tzinfo)
        if 0<=now-target.timestamp()<cfg["window"]*60:
            return date.isoformat()
    return None


def snapshot(db,radio):
    job=db.execute("SELECT * FROM request WHERE radio=?",(radio,)).fetchone()
    sch=db.execute("SELECT * FROM schedule WHERE radio=?",(radio,)).fetchone()
    return dict(request=dict(job) if job else None,
                schedule=json.loads(sch["cfg"]) if sch else None, mail_note=sch["note"] if sch else "")


def edit(db,radio,action,data,invoke=command,now=None):
    if not RADIO.fullmatch(radio): raise ValueError("Unknown radio name.")
    now = int(time.time()) if now is None else now
    if action=="schedule":
        cfg=config(data)
        with db:
            db.execute("""INSERT INTO schedule VALUES(?,?,'','Saved') ON CONFLICT(radio)
              DO UPDATE SET cfg=excluded.cfg,note=excluded.note""",(radio,json.dumps(cfg)))
    elif action=="cancel":
        with db:
            db.execute("DELETE FROM request WHERE radio=?",(radio,))
    elif action=="queue":
        app=data.get("app","");policy=data.get("policy","");ttl=data.get("minutes")
        if not RADIO.fullmatch(str(app)) or policy not in ("keep","release","resume") or type(ttl) is not int or not 1<=ttl<=1440:
            raise ValueError("Choose an installed application, return policy and expiry.")
        station=invoke("radio","status",radio,"--json")
        rec=station["radios"].get(radio)
        if not rec: raise ValueError("Radio profile unavailable.")
        programs=invoke("app","list","--json")
        if not any(row["name"]==app and row["kind"]=="radio" and row["installed"] for row in programs):
            raise ValueError("Install the radio program before queuing it.")
        former=rec.get("owner") or ""
        if app==former: raise ValueError("This program already owns the radio.")
        current=snapshot(db,radio)["request"]
        if current and current["state"] in ("waiting","active","checking","uncertain"):
            raise ValueError("Clear the existing request before queuing another.")
        with db:
            db.execute("INSERT OR REPLACE INTO request VALUES(?,?,?,?,?,'waiting',?,?)",
                       (radio,app,former,policy,now+60*ttl,rec.get("assignment_epoch",0),"Waiting for the current owner to stop or release this radio."))
    elif action!="get":
        raise ValueError("Unknown station planner action.")
    return snapshot(db,radio)


def update_job(db,job,state,note,epoch=None):
    with db:
        db.execute("UPDATE request SET state=?,note=?,epoch=? WHERE radio=?",
                   (state,note,job["epoch"] if epoch is None else epoch,job["radio"]))


def service_job(db,job,now,invoke):
    radio,app=job["radio"],job["app"]
    if job["state"]=="checking":
        update_job(db,job,"uncertain","The station restarted during a handoff. Check the assignment before queuing again.")
        return
    if job["state"]=="waiting" and now>=job["expires"]:
        update_job(db,job,"expired","The request expired."); return
    handoff_started = False
    try:
        rec=invoke("radio","status",radio,"--json")["radios"][radio]
        owner=rec.get("owner") or ""; epoch=rec.get("assignment_epoch",0)
        if job["state"]=="active":
            if owner!=app or epoch!=job["epoch"]:
                update_job(db,job,"complete","Assignment changed at the radio desk.");return
            target=job["former"] if job["policy"]=="resume" else ""
        else:
            same_assignment = owner == job["former"] and epoch == job["epoch"]
            just_released = bool(job["former"]) and not owner and epoch == job["epoch"] + 1
            if not (same_assignment or just_released):
                update_job(db,job,"cancelled","A different radio assignment superseded this request.")
                return
            target=app
        update_job(db,job,"checking","Checking the radio and its current owner.")
        handoff_started = True
        outcome=invoke("radio","handoff-idle",radio,owner or "-",str(epoch),target or "-","--json")
        if not outcome["changed"]:
            update_job(db,job,job["state"],job["note"])
            return
        if job["state"]=="active":
            update_job(db,job,"complete","Saved return policy completed.");return
        state="complete" if job["policy"]=="keep" else "active"
        update_job(db,job,state,"Assigned to "+app+".",outcome["epoch"])
    except (OSError,ValueError,KeyError,subprocess.TimeoutExpired) as exc:
        if handoff_started:
            update_job(db,job,"uncertain","Check the radio assignment before retrying. " + str(exc)[:180])
        else:
            update_job(db,job,job["state"],str(exc)[:260])


def service_mail(db,row,now,invoke):
    cfg=json.loads(row["cfg"])
    slot=due_date(cfg,now) if cfg["enabled"] else None
    if not slot or slot==row["last"]:return
    try:
        payload=None
        if cfg["transport"]!="internet":
            report=invoke("gateway","get",row["radio"],"--json")
            live=report.get("live",{}); kb=live.get("keyboard") or {}
            if live.get("state")!="Listening" or live.get("busy") is not False or kb.get("unavailable") or "session" not in kb:
                raise ValueError(kb.get("unavailable") or "Waiting for the assigned gateway and a clear channel.")
            payload=dict(action=cfg["transport"],peer=cfg["peer"],visit=live["visit"],session=kb["session"])
        # Commit before submitting to the modem. A reboot cannot duplicate an uncertain RF call.
        with db:
            db.execute("UPDATE schedule SET last=?,note=? WHERE radio=?",(slot,"Submitting scheduled exchange.",row["radio"]))
        if payload:
            invoke("gateway","keyboard",row["radio"],"--json",data=payload)
        else:
            invoke("netmail","start","--json")
        note="Scheduled exchange submitted. Check the mail session history for delivery."
    except (OSError,KeyError,ValueError,subprocess.TimeoutExpired) as exc:
        note=str(exc)[:260]
    if note!=row["note"]:
        with db:db.execute("UPDATE schedule SET note=? WHERE radio=?",(note,row["radio"]))


def tick(db,now=None,invoke=command):
    now=int(time.time()) if now is None else now
    for job in db.execute("SELECT * FROM request WHERE state IN ('waiting','active','checking')").fetchall():
        service_job(db,job,now,invoke)
    for row in db.execute("SELECT * FROM schedule").fetchall():
        service_mail(db,row,now,invoke)


def main():
    os.umask(0o077)
    folder=Path(os.getenv("DXB_STATE_DIR","/var/lib/dxberry"))/"station-planner"
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/"lock").open("a") as lock, closing(db_open(folder/"operations.db")) as db:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if sys.argv[1]=="tick": tick(db);return
        raw=sys.stdin.buffer.read(4097)
        if len(raw)>4096:raise ValueError("Request too large.")
        reply=edit(db,sys.argv[2],sys.argv[1],json.loads(raw or b"{}"))
        print(json.dumps(reply))


if __name__=="__main__":
    try:main()
    except (KeyError,ValueError,OSError,sqlite3.Error,subprocess.TimeoutExpired) as exc:sys.exit(str(exc))
