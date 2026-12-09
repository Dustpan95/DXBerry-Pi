"""List and read saved fldigi pictures in the per-radio image directories."""
import base64
import hashlib
import html
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys

CHUNK = 256 * 1024
MAX_IMAGE = 32 * 1024 * 1024
SIGNATURE = b"\x89PNG\r\n\x1a\n"


def directories(root):
    paths = [root / "images"]
    config = root / "fldigi_def.xml"
    try:
        if config.stat().st_size > 2 * 1024 * 1024:
            raise ValueError("fldigi configuration is too large to read.")
        # fldigi includes literal control characters in comments in its own
        # settings file. Read just the scalar it writes, like dxb_xml_get.
        setting = re.search(r"<WEFAXSAVEDIR>([^<>]*)</WEFAXSAVEDIR>", config.read_text(errors="replace"))
        custom = html.unescape(setting.group(1)).strip() if setting else ""
    except FileNotFoundError:
        custom = ""
    note = ""
    if custom:
        path = Path(custom).expanduser()
        if not path.is_absolute():
            path = root / path
        if path.resolve().is_relative_to(root.resolve()):
            if path.resolve() != paths[0].resolve():
                paths.append(path)
        else:
            note = "fldigi saves weatherfax outside this radio’s profile. Open its native image viewer or select a folder inside the profile to show future charts here."
    return paths, note


def inspect(directory, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    try:
        item = os.fstat(fd)
        if not stat.S_ISREG(item.st_mode) or not 33 <= item.st_size <= MAX_IMAGE:
            raise ValueError("Unsupported saved image size.")
        header = os.read(fd, 24)
        if len(header) < 24 or header[:16] != SIGNATURE + b"\x00\x00\x00\rIHDR":
            raise ValueError("Invalid PNG image.")
        width, height = struct.unpack(">II", header[16:24])
        if not width or not height or width * height > 40000000:
            raise ValueError("Image dimensions exceed the viewer limit.")
        token = hashlib.sha256(f"{item.st_dev}:{item.st_ino}:{item.st_mtime_ns}:{item.st_size}".encode()).hexdigest()
        details = dict(name=name, id=token, width=width, height=height, size=item.st_size, ts=item.st_mtime)
        return fd, details
    except BaseException:
        os.close(fd)
        raise


def operate(root, action, req):
    if not isinstance(req, dict):
        raise ValueError("Invalid picture request.")
    if root.is_symlink():
        raise ValueError("The gallery needs a per-radio profile directory.")
    paths, note = directories(root)
    selected = req.get("name", "")
    offset = req.get("offset", 0)
    if action == "picture" and (not isinstance(selected, str) or not selected.lower().endswith(".png") or "/" in selected
            or not re.fullmatch("[a-f0-9]{64}", str(req.get("id", ""))) or type(offset) is not int or offset < 0):
        raise ValueError("Invalid picture selection.")
    if action not in ("pictures", "picture"):
        raise ValueError("Unknown picture operation.")
    found = {}
    for path in paths:
        if not path.resolve().is_relative_to(root.resolve()) or not path.is_dir():
            continue
        directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            names = [selected] if action == "picture" else os.listdir(directory)
            for name in names:
                if not name.lower().endswith(".png"):
                    continue
                try:
                    fd, details = inspect(directory, name)
                except (OSError, ValueError):
                    continue
                try:
                    if action == "pictures":
                        found[details["id"]] = details
                    elif req["id"] == details["id"] and offset < details["size"]:
                        data = os.pread(fd, CHUNK, offset)
                        if not data or os.fstat(fd).st_size != details["size"]:
                            raise ValueError("The image changed. Refresh the gallery.")
                        return dict(offset=offset, data=base64.b64encode(data).decode(), size=details["size"])
                finally:
                    os.close(fd)
        finally:
            os.close(directory)
    if action == "picture":
        raise ValueError("The image changed or moved. Refresh the gallery.")
    rows = sorted(found.values(), key=lambda row: row["ts"], reverse=True)
    start = req.get("page", 0)
    if type(start) is not int or not 0 <= start <= 99999:
        raise ValueError("Invalid gallery page.")
    return dict(images=rows[start*24:(start+1)*24], total=len(rows), note=note)


if __name__ == "__main__":
    try:
        root = Path.home() / (".fldigi-" + sys.argv[2])
        print(json.dumps(operate(root, sys.argv[1], json.loads(sys.stdin.buffer.read(4096) or b"{}"))))
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
