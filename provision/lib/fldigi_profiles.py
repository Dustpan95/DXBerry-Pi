"""Per-radio fldigi RTTY profile choices and scheduled weatherfax reception."""
from datetime import timedelta
from pathlib import Path
import json
import os
import re
import tempfile

BAUD = (45, 45.45, 50, 56, 75, 100, 110, 150, 200, 300)
SHIFT = (23, 85, 160, 170, 182, 200, 240, 350, 425, 850)
STOPS = (1, 1.5, 2)
FIELDS = {"baud": ("RTTYBAUD", BAUD), "shift": ("RTTYSHIFT", SHIFT), "stop": ("RTTYSTOP", STOPS)}


def preset_values(data):
    if not isinstance(data, dict) or set(data) != {"name", *FIELDS}:
        raise ValueError("Choose a preset name, baud rate, shift and stop bits.")
    if not isinstance(data["name"], str) or not re.fullmatch(r"[\w .()-]{1,32}", data["name"]):
        raise ValueError("Choose a name of 1–32 letters, numbers or spaces.")
    for field, (_, choices) in FIELDS.items():
        if type(data[field]) not in (int, float) or data[field] not in choices:
            raise ValueError(f"Choose a supported {field} value.")
    return {field: data[field] for field in FIELDS}


def read_profile(path):
    if not path.is_file():
        return {}
    text = path.read_bytes()
    result = {}
    for key, (tag, choices) in FIELDS.items():
        match = re.search(b"<%s>(-?\\d+)</%s>" % (tag.encode(),tag.encode()), text)
        if match and 0 <= int(match[1]) < len(choices):
            result[key] = choices[int(match[1])]
        elif key == "shift" and match and int(match[1]) == -1:
            custom = re.search(rb"<RTTYCUSTOMSHIFT>(\d+)</RTTYCUSTOMSHIFT>", text)
            if custom:
                result[key] = int(custom[1])
    return result


def apply_profile(path, values):
    # fldigi writes unescaped controls in comments. Preserve its bytes and other desktop settings.
    text = path.read_bytes()
    for key, (tag, choices) in FIELDS.items():
        name = tag.encode()
        content = b"<%s>%d</%s>" % (name, choices.index(values[key]), name)
        pattern = b"<%s>[^<>]*</%s>" % (name, name)
        if re.search(pattern,text):
            text = re.sub(pattern, lambda _: content, text, count=1)
        elif b"</FLDIGI_DEFS>" in text:
            text = text.replace(b"</FLDIGI_DEFS>", content+b"\n</FLDIGI_DEFS>",1)
        else:
            raise ValueError("The fldigi profile is incomplete.")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        staged = Path(tmp.name)
        try:
            tmp.write(text)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(staged,path)
        finally:
            staged.unlink(missing_ok=True)


def fax_settings(data):
    if not isinstance(data,dict) or set(data) != {"enabled","start","end","center"} or type(data["enabled"]) is not bool:
        raise ValueError("Set the chart window and published center frequency.")
    if type(data["center"]) is not int or not 100000 <= data["center"] <= 30000000:
        raise ValueError("Enter a published center between 100 and 30,000 kHz.")
    for key in ("start","end"):
        if not isinstance(data[key],str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",data[key]):
            raise ValueError("Enter the start and end in UTC.")
    if data["start"] == data["end"]:
        raise ValueError("Choose different start and end times.")
    return data


def fax_tick(db, rpc, now, address, cat=None):
    from fldigi_operator import get, setting, due
    from mercury_gateway_host import rig
    cfg = get(db,"fax",None)
    trip = get(db,"faxTrip",{})
    if not cfg and not trip:
        return
    operation = cat or (lambda *args: rig(*args,address=address))
    window = cfg and due(cfg,now)
    day = now.date()
    if window and cfg["start"] > cfg["end"] and now.strftime("%H:%M") < cfg["end"]:
        day -= timedelta(days=1)
    day = day.isoformat()
    slot = (day + "/" + cfg["start"] + "/" + str(cfg["center"])) if cfg else ""
    if not trip and (not window or get(db,"lastFax","") == slot):
        return
    if trip and trip["slot"] == slot and window:
        return
    if rpc.main.get_trx_state() != "RX" or operation("t") != ["0"]:
        return
    decoder = rpc.modem.get_name()
    mode = operation("m")[0]
    frequency = int(float(operation("f")[0]))
    if trip:
        if decoder != trip["decoder"] or mode != trip["mode"] or frequency != trip["target"]:
            message = "Window ended. The operator’s current tuning was kept."
        else:
            if operation("t") != ["0"]:
                return
            operation("F",str(trip["home"]))
            if int(float(operation("f")[0])) != trip["home"]:
                raise ValueError("Radio has not confirmed its return frequency.")
            message = "Window ended. Original receive frequency restored."
        setting(db,"faxTrip",{})
        setting(db,"faxStatus",message)
        return
    if decoder not in ("WEFAX576","WEFAX288") or mode not in ("USB","PKTUSB","DATA-U","USB-D"):
        raise ValueError("Waiting for fldigi weatherfax and an upper-sideband radio profile.")
    target = cfg["center"] - 1900
    if frequency <= 0 or operation("t") != ["0"]:
        return
    rpc.main.rx_only()
    # Record the original dial before CAT. A restart can still restore the original frequency.
    with db:
        for key,value in (("faxTrip",dict(slot=slot,home=frequency,target=target,mode=mode,decoder=decoder)),("lastFax",slot)):
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)",(key,json.dumps(value)))
    operation("F",str(target))
    if int(float(operation("f")[0])) != target:
        raise ValueError("Radio has not confirmed the scheduled weatherfax dial.")
    setting(db,"faxStatus",f"Receiving weatherfax on {target/1000:.3f} kHz USB.")
