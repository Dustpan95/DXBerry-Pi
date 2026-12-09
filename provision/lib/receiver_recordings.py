"""Store recordings and decode HFDL under the receiver's unprivileged account."""
import base64
import binascii
import fcntl
import json
import math
import os
from pathlib import Path
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

CHUNK = 96 * 1024
MIB = 1024 * 1024
LIMITS = {"hfdl": 64*MIB, "satdump": 512*MIB}


def integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("Invalid " + label + ".")
    return value


def tune(data):
    fmt = data.get("format")
    if fmt not in ("CS16", "CU8", "CF32"):
        raise ValueError("Select the recording's I/Q format.")
    rate = integer(data.get("rate"), 12000, 1000000, "sample rate")
    center, channel = data.get("center"), data.get("channel")
    if any(type(v) not in (float, int) or not math.isfinite(v) or not 1000 <= v <= 30000 for v in (center, channel)):
        raise ValueError("Enter center and channel frequencies in kHz, from 1000 to 30000.")
    if abs(center-channel)*1000 + 1500 > rate/2:
        raise ValueError("The HFDL channel falls outside the recorded passband.")
    return ["--sample-format", fmt, "--sample-rate", str(rate), "--centerfreq", str(center), str(channel)]


def bounds():
    for limit, value in ((resource.RLIMIT_FSIZE, 4*MIB), (resource.RLIMIT_CPU, 35), (resource.RLIMIT_AS, 640*MIB)):
        resource.setrlimit(limit, (value, value))


def decode(path, data):
    args = tune(data)
    frame = {"CU8":2, "CS16":4, "CF32":8}[data["format"]]
    if path.stat().st_size % frame:
        raise ValueError("Recording size does not match this I/Q sample format.")
    with tempfile.TemporaryDirectory(dir=path.parent) as td:
        out = Path(td)/"messages"
        with (Path(td)/"errors").open("wb") as errors:
            proc = subprocess.run(["dumphfdl","--output","decoded:json:file:path="+str(out),
                                   "--iq-file",str(path),*args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=errors, timeout=42, preexec_fn=bounds)
        if proc.returncode:
            raise ValueError("HFDL decode failed. Check sample format, sample rate and channel frequency.")
        messages = out.read_bytes() if out.exists() else b""
        count = sum(bool(line.strip()) for line in messages.splitlines())
        # Preserve the complete decoder output. Limit one browser response to fit the station CLI.
        (path.parent/"decoded.jsonl").write_bytes(messages)
        return {"count":count, "page":page(path.parent,0)}


def page(folder, start):
    integer(start,0,4*MIB,"offset")
    path = folder/"decoded.jsonl"
    if not path.exists():
        raise ValueError("Decode the recording first.")
    with path.open("rb") as src:
        src.seek(start)
        raw = src.read(8192)
        return {"data":base64.b64encode(raw).decode(), "next":src.tell(), "done":src.tell()>=path.stat().st_size}


def operate(home, kind, request):
    if kind not in LIMITS or not isinstance(request,dict):
        raise ValueError("Choose a receiver.")
    root = home/"recordings"
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (root/".lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Another recording operation is running. Try again when it finishes.") from None
        saved = {}
        for meta in root.glob("*/record.json"):
            record = json.loads(meta.read_text())
            path = meta.parent/record["name"]
            used = path.stat()
            if used.st_size != record["size"] and time.time()-used.st_mtime > 86400:
                shutil.rmtree(meta.parent)
                continue
            saved[meta.parent.name] = dict(record, received=used.st_size, id=meta.parent.name,
                                          decoded=(meta.parent/"decoded.jsonl").is_file())
        action = request.get("action")
        if action == "list":
            return {"items":list(saved.values())}
        if action == "begin":
            name = request.get("name")
            if not isinstance(name,str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._ -]{0,99}",name) or name in ("record.json","decoded.jsonl"):
                raise ValueError("Use a filename of up to 100 letters, digits, spaces, dots, dashes or underscores.")
            size = integer(request.get("size"),1,LIMITS[kind],"recording size")
            if len(saved)>=4 or shutil.disk_usage(root).free < size + 128*MIB:
                raise ValueError("Remove a saved recording or free space on the Pi before uploading.")
            key = uuid.uuid4().hex
            folder = root/key
            folder.mkdir(mode=0o700)
            try:
                (folder/name).touch(mode=0o600)
                (folder/"record.json").write_text(json.dumps(dict(name=name,size=size)))
            except OSError:
                shutil.rmtree(folder); raise
            return {"id":key,"received":0}
        key = request.get("id")
        if not isinstance(key,str) or key not in saved:
            raise ValueError("Choose a saved recording.")
        item = saved[key]
        folder = root/key
        path = folder/item["name"]
        if action == "remove":
            shutil.rmtree(folder)
            return {"removed":True}
        if action == "chunk":
            offset = integer(request.get("offset"),0,item["size"],"upload offset")
            raw = base64.b64decode(request.get("data",""),validate=True)
            if not 0<len(raw)<=CHUNK or offset+len(raw)>item["size"]:
                raise ValueError("Invalid upload chunk.")
            with path.open("r+b") as out:
                out.seek(offset)
                if offset<item["received"] and out.read(len(raw))==raw:
                    return {"received":item["received"]}
                if offset!=item["received"]:
                    raise ValueError("The upload offset changed. Select the recording again to resume.")
                out.write(raw)
            return {"received":offset+len(raw)}
        if item["received"]!=item["size"]:
            raise ValueError("Finish uploading the recording first.")
        if action=="decode" and kind=="hfdl": return decode(path,request)
        if action=="page" and kind=="hfdl": return page(folder,request.get("offset",0))
        raise ValueError("Unknown recording operation.")


if __name__=="__main__":
    try:
        os.umask(0o077)
        # The root-facing controller has already selected the service account and home.
        if os.geteuid()==0: raise ValueError("Recording tools require the receiver account.")
        body=sys.stdin.buffer.read(150001)
        if len(body)>150000: raise ValueError("Upload chunk too large.")
        print(json.dumps(operate(Path(sys.argv[1]),sys.argv[2],json.loads(body))))
    except (ValueError,OSError,TypeError,binascii.Error,subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
