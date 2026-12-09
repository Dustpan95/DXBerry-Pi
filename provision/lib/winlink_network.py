"""Operator-started Internet mail and RMS directory. No modem or rig-control endpoints."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time

from winlink_mail import CALL

CMS = "telnet://{mycall}:CMSTelnet@cms.winlink.org:8772/wl2k"
SERVICES = ("PUBLIC", "MERCURY")


def ledger(home):
    root = home / ".local/share/dxberry-winlink-network"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root


def database(home):
    db = sqlite3.connect(ledger(home) / "sessions.db", timeout=5)
    db.execute("CREATE TABLE IF NOT EXISTS session(id INTEGER PRIMARY KEY, started INTEGER, ended INTEGER, result TEXT, sent INTEGER, received INTEGER)")
    return db


def history(home):
    with contextlib.closing(database(home)) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute("SELECT * FROM session ORDER BY id DESC LIMIT 30")]


def private_env(work):
    return dict(os.environ, HOME=str(work), XDG_CONFIG_HOME=str(work/"config"), XDG_DATA_HOME=str(work/"data"),
                XDG_STATE_HOME=str(work/"state"), XDG_CACHE_HOME=str(work/"cache"))


def exchange(home, destination=CMS):
    config = home / ".config/pat/config.json"
    if not config.is_file():
        raise ValueError("Save your Pat account in Winlink Mail first.")
    with contextlib.closing(database(home)) as db, tempfile.TemporaryDirectory() as td:
        work = Path(td)
        db.execute("UPDATE session SET ended=?,result='Interrupted' WHERE ended IS NULL", (int(time.time()),))
        cur = db.execute("INSERT INTO session(started,result) VALUES(?,?)", (int(time.time()), "Connecting"))
        key = cur.lastrowid
        db.commit()
        result, sent, received = "Exchange incomplete", 0, 0
        fd = os.open(config.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                result = "Mailbox in use by another Pat session"
                return
            canonical = json.loads(config.read_text())
            call = canonical.get("mycall", "")
            if not isinstance(call, str) or not CALL.fullmatch(call):
                raise ValueError("Save a valid callsign in Winlink Mail.")
            account = {k: canonical[k] for k in ("mycall","secure_login_password","auxiliary_addresses","locator","auto_download_size_limit") if k in canonical}
            account["version_reporting_disabled"] = True
            (work/"config.json").write_text(json.dumps(account))
            state = work/"state/pat"
            state.mkdir(parents=True)
            marker = ".account-confirmed_" + call + ".json"
            approved = home/".local/state/pat"/marker
            if approved.is_file():
                shutil.copyfile(approved, state/marker)
            hooks = work/"prehooks"
            hooks.mkdir()
            mailbox = home/".local/share/pat/mailbox"
            events = work/"events.json"
            # Only the fixed CMS endpoint reaches this path from the station.
            proc = subprocess.Popen(["pat","--config",str(work/"config.json"),"--mbox",str(mailbox),"--log",str(work/"pat.log"),
                "--event-log",str(events),"--prehooks",str(hooks),"connect",destination.replace("{mycall}",call)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=private_env(work), cwd=work)
            try:
                proc.wait(timeout=220)
            except (subprocess.TimeoutExpired, InterruptedError):
                result = "Cancelled or timed out"
                raise
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
            if events.exists():
                for line in events.read_text(errors="replace").splitlines():
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(event,dict) and event.get("what")=="exchange":
                        result = "Exchange complete" if event.get("success") is True else "Exchange incomplete"
                        sent = len(event.get("sent") or [])
                        received = len(event.get("received") or [])
        finally:
            os.close(fd)
            db.execute("UPDATE session SET ended=?,result=?,sent=?,received=? WHERE id=?", (int(time.time()),result,sent,received,key))
            db.commit()


def channels(raw, service):
    if raw.get("ErrorCode",0) != 0 or not isinstance(raw.get("Gateways"),list):
        raise ValueError("Winlink returned an invalid gateway directory.")
    for gateway in raw["Gateways"]:
        call = gateway.get("Callsign", "")
        if not isinstance(call,str) or not CALL.fullmatch(call):
            continue
        for ch in gateway.get("GatewayChannels", []):
            if str(ch.get("ServiceCode", "")).upper() != service:
                continue
            freq = ch.get("Frequency")
            mode = str(ch.get("SupportedModes",""))[:64]
            if type(freq) not in (float,int) or not 100000 <= freq <= 10000000000 or not mode:
                continue
            # Pat app/freq.go uses the published centre for FM and an SSB audio offset for these HF modes.
            offset = 1500 if "FM" not in mode.upper() and any(x in mode.upper() for x in ("PACTOR","ARDOP","VARA","MERCURY")) else 0
            yield dict(call=call, mode="Mercury HF" if service=="MERCURY" else mode, listing=mode,
                       service=service, center=int(freq), dial=int(freq)-offset, grid=str(ch.get("Gridsquare",""))[:8],
                       hours=str(ch.get("OperatingHours",""))[:120], reported=str(gateway.get("LastStatus",""))[:60])


def refresh(home):
    errors = []
    for service in SERVICES:
        try:
            with tempfile.TemporaryDirectory() as td:
                work=Path(td)
                cfg=work/"config.json"
                cfg.write_text(json.dumps({"service_codes":[service],"version_reporting_disabled":True}))
                subprocess.run(["pat","--config",str(cfg),"--log",str(work/"pat.log"),"rmslist","-d"],
                               cwd=work, env=private_env(work), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=22, check=True)
                cache = "rmslist" + ("" if service=="PUBLIC" else "-"+service) + ".json"
                data=list(channels(json.loads((work/"data/pat"/cache).read_text()),service))
                root=ledger(home)
                with tempfile.NamedTemporaryFile(dir=root, delete=False, mode="w") as tmp:
                    json.dump({"checked":int(time.time()),"rows":data},tmp)
                os.replace(tmp.name, root/(service+".json"))
        except (OSError, ValueError, subprocess.SubprocessError):
            errors.append(service)
    return errors


def directory(home, query):
    rows=[]
    dates={}
    search=str(query.get("search","")).upper()[:40]
    service=query.get("service","")
    page=query.get("page",0)
    if type(page) is not int or not 0 <= page <= 10000 or service not in ("",*SERVICES):
        raise ValueError("Invalid directory selection.")
    for code in SERVICES:
        path=ledger(home)/(code+".json")
        if not path.exists() or (service and service!=code):
            continue
        data=json.loads(path.read_text())
        dates[code]=data["checked"]
        rows.extend(row for row in data["rows"] if any(search in row[k].upper() for k in ("call","grid","mode")))
    rows.sort(key=lambda r:(r["call"],r["dial"],r["mode"]))
    return dict(rows=rows[page*30:(page+1)*30],total=len(rows),checked=dates,page=page)


def cancel(signum, frame):
    raise InterruptedError("Exchange cancelled.")


if __name__=="__main__":
    try:
        home=Path.home()
        op=sys.argv[1]
        if op=="exchange":
            signal.signal(signal.SIGTERM,cancel)
            exchange(home)
        else:
            q=json.load(sys.stdin)
            if not isinstance(q,dict):
                raise ValueError("Expected an object.")
            if op=="history":
                result=dict(history=history(home),running=os.getenv("DXB_NETMAIL_RUNNING")=="yes")
            elif op in ("directory","refresh"):
                errors=refresh(home) if op=="refresh" else []
                result=dict(directory(home,q),failed=errors)
            else:
                raise ValueError("Unknown action.")
            print(json.dumps(result))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
