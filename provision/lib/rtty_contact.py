"""Queue RTTY contacts for the station's existing ADIF logbook uploader."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile


def contact(data, station):
    if not isinstance(data, dict) or set(data) != {"call", "sent", "received", "utc", "khz"}:
        raise ValueError("Enter the callsign, reports, UTC and dial frequency.")
    call = str(data["call"]).strip().upper()
    if not re.fullmatch(r"[A-Z0-9/]{3,16}", call) or not any(c.isdigit() for c in call):
        raise ValueError("Enter the other station’s callsign.")
    if not re.fullmatch(r"[A-Z0-9/]{3,16}", station):
        raise ValueError("Set your station callsign before logging.")
    for key in ("sent", "received"):
        if not re.fullmatch(r"[1-5][1-9][1-9]", str(data[key])):
            raise ValueError("Enter three-digit RST reports.")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", str(data["utc"])):
        raise ValueError("Enter the contact time in UTC.")
    utc = datetime.strptime(data["utc"], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
    if utc.year < 1970 or utc.timestamp() > datetime.now(timezone.utc).timestamp() + 60:
        raise ValueError("The contact time must be in the past or current UTC minute.")
    if not re.fullmatch(r"\d{1,9}(\.\d{1,3})?", str(data["khz"])):
        raise ValueError("Enter the dial frequency in kHz.")
    hz = round(float(data["khz"]) * 1000)
    if hz < 1000:
        raise ValueError("Enter a positive dial frequency of at least 1 kHz.")
    fields = dict(STATION_CALLSIGN=station, CALL=call, QSO_DATE=utc.strftime("%Y%m%d"),
                  TIME_ON=utc.strftime("%H%M"), MODE="RTTY", FREQ=f"{hz / 1e6:.6f}",
                  RST_SENT=data["sent"], RST_RCVD=data["received"])
    body = "".join(f"<{key}:{len(str(value))}>{value}" for key, value in fields.items()) + "<EOR>\n"
    identity = "|".join(str(fields[k]) for k in ("STATION_CALLSIGN","CALL","QSO_DATE","TIME_ON","MODE","FREQ"))
    return utc, hashlib.sha256(identity.encode()).hexdigest(), body


def enqueue(queue, data, station, limit):
    """Caller holds the station queue lock. Keep each receipt after its pending link moves."""
    utc, identity, body = contact(data, station)
    archive = queue / "rtty"
    archive.mkdir(mode=0o700, exist_ok=True)
    record = archive / identity
    name = f"{int(utc.timestamp())}-{int(identity,16)}.adi"
    duplicate = record.exists()
    if duplicate:
        if (record / "contact.adi").read_text() != body:
            raise ValueError("This contact is already logged with different reports.")
    else:
        if sum(1 for _ in queue.glob("[0-9]*-[0-9]*.adi")) >= limit:
            raise ValueError("The station logbook queue is full. Retry after it flushes.")
        with tempfile.TemporaryDirectory(dir=archive) as tmp:
            stage = Path(tmp) / "receipt"
            stage.mkdir(mode=0o700)
            saved = stage / "contact.adi"
            saved.write_text(body)
            os.link(saved, stage / name)
            stage.rename(record)
    pending = record / name
    if pending.exists():
        pending.rename(queue / name)
    return {"status": "Contact already logged." if duplicate else "Contact saved for the station logbook."}


def recover(queue):
    # The pending hard link only exists after an interrupted initial submission.
    for pending in (queue / "rtty").glob("*/[0-9]*-[0-9]*.adi"):
        pending.rename(queue / pending.name)


if __name__ == "__main__":
    import sys
    try:
        queue = Path(sys.argv[2])
        if sys.argv[1] == "recover":
            recover(queue)
        else:
            print(json.dumps(enqueue(queue, json.loads(sys.stdin.buffer.read(1025)),
                                     os.environ["DXB_MY_CALL"], int(sys.argv[3]))))
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
