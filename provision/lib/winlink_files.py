"""Station-side attachment staging and bounded reads of native Pat B2 files."""
import base64
import fcntl
import hashlib
import json
import os
import re
import time
from pathlib import Path

CHUNK = 16384
MAX_FILE = 512 * 1024
MAX_STAGED = 8 * 1024 * 1024


def descriptor(data):
    if data is None:
        return None
    if not isinstance(data, dict) or set(data) != {"name", "size", "sha256"}:
        raise ValueError("Invalid attachment reference.")
    name, size, digest = data["name"], data["size"], data["sha256"]
    if (not isinstance(name, str) or not name.isprintable() or name.startswith((".", "-"))
            or not name.strip() or name != name.strip() or len(name.encode()) > 200 or any(c in name for c in '/\\:')
            or type(size) is not int or not 1 <= size <= MAX_FILE or not isinstance(digest, str)
            or not re.fullmatch("[a-f0-9]{64}", digest)):
        raise ValueError("Use a printable filename of up to 200 UTF-8 bytes and a file of 1 byte to 512 KiB.")
    return {"name":name, "size":size, "sha256":digest}


def saved_path(root, file):
    return root / ".dxberry-files" / file["sha256"]


def upload(root, data):
    file = descriptor(data.get("file"))
    off = data.get("offset")
    if not file or type(off) is not int or not 0 <= off < file["size"] or not isinstance(data.get("data"), str):
        raise ValueError("Invalid attachment offset.")
    chunk = base64.b64decode(data["data"], validate=True)
    if not 0 < len(chunk) <= CHUNK or off + len(chunk) > file["size"]:
        raise ValueError("Invalid attachment chunk.")
    final = saved_path(root, file)
    folder = final.parent
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    part = folder / (final.name + ".part")
    with (folder/"lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if final.exists():
            if final.stat().st_size != file["size"]:
                raise ValueError("The upload size changed.")
            os.utime(final)
            return {"offset":file["size"], "ready":True}
        if not part.exists():
            active = root / ".dxberry-drafts/draft.json"
            try:
                draft = json.loads(active.read_text()).get("attachment")
            except FileNotFoundError:
                draft = None
            protected = draft.get("sha256") if isinstance(draft, dict) else None
            entries = []
            for item in folder.iterdir():
                if item.name == "lock":
                    continue
                stat = item.stat()
                if item.name != protected and time.time() - stat.st_mtime > 48 * 3600:
                    item.unlink()
                else:
                    entries.append(stat.st_size if not item.name.endswith(".part") else MAX_FILE)
            if len(entries) >= 128 or sum(entries) + MAX_FILE > MAX_STAGED:
                raise ValueError("Attachment staging is full. Saved drafts are retained while old temporary uploads expire.")
        with part.open("a+b") as stream:
            position = stream.tell()
            if position == off:
                stream.write(chunk)
                stream.flush()
            elif position >= off + len(chunk):
                stream.seek(off)
                if stream.read(len(chunk)) != chunk:
                    raise ValueError("Retry the upload with the original file.")
            else:
                raise ValueError("Attachment chunks arrived out of sequence.")
            end = stream.seek(0, 2)
            if end < file["size"]:
                return {"offset":end,"ready":False}
            stream.seek(0)
            if end != file["size"] or hashlib.file_digest(stream,"sha256").hexdigest() != final.name:
                part.unlink()
                raise ValueError("The attachment checksum did not match. Select the original file and retry.")
            os.fsync(stream.fileno())
        part.replace(final)
        directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        return {"offset":end,"ready":True}


def sections(stream, body_length, headers):
    """Find native B2 section boundaries without loading the whole message into memory."""
    end = os.fstat(stream.fileno()).st_size
    stream.seek(body_length, 1)
    parts = []
    for header in headers:
        if stream.readline(3) not in (b"\r\n", b"\n"):
            raise ValueError("Malformed attachment boundary.")
        size, sep, name = header.partition(" ")
        if not sep or not size.isascii() or not size.isdecimal() or len(size)>12:
            raise ValueError("Invalid attachment header.")
        size = int(size)
        start = stream.tell()
        if start + size > end:
            raise ValueError("The attachment is incomplete.")
        name = Path(name.replace("\\", "/")).name
        name = "".join(c for c in name if c.isprintable() and c != ":").strip(" .")[:100] or "attachment.bin"
        parts.append((name,size,start))
        stream.seek(size, 1)
    return parts
