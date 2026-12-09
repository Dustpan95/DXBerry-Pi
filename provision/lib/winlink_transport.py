"""Pat transport profiles and native modem configuration for a single assigned radio."""
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
import tempfile

MODES = ("ardop", "packet300", "packet1200", "agwpe", "xara", "varahf", "varafm", "pactor", "kenwood")
DEFAULT = {"mode": "ardop"}


def endpoint(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[\w.-]+|\[[a-fA-F0-9:]+\]):[0-9]{1,5}", value, re.ASCII):
        raise ValueError("Enter a modem hostname or IP address followed by its port.")
    host, port = value.rsplit(":", 1)
    if not 1 <= int(port) < 65535:
        raise ValueError("Invalid modem port.")
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        if not all(re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label) for label in host.split(".")):
            raise ValueError("Invalid modem hostname.") from None
    else:
        if ip.is_multicast or ip.is_unspecified or str(ip) == "255.255.255.255":
            raise ValueError("Choose the address of one modem.")
    return value


def choice(value, options, label):
    if type(value) is not int or value not in options:
        raise ValueError("Invalid " + label + ".")
    return value


def profile(data):
    if not isinstance(data, dict) or data.get("mode") not in MODES:
        raise ValueError("Select a supported modem profile.")
    mode = data["mode"]
    result = {"mode": mode}
    if mode in ("agwpe", "varahf", "varafm"):
        result["endpoint"] = endpoint(data.get("endpoint"))
    if mode == "agwpe":
        result["channel"] = choice(data.get("channel", 0), range(4), "AGWPE radio port")
    if mode in ("xara", "varahf"):
        result["bandwidth"] = choice(data.get("bandwidth", 500), (500, 2300, 2750), "HF bandwidth")
    if mode in ("pactor", "kenwood"):
        path = data.get("path")
        if not isinstance(path, str) or not re.fullmatch(r"/dev/serial/by-id/[a-zA-Z0-9._+:-]{1,220}", path) or Path(path).name in (".", ".."):
            raise ValueError("Choose the controller’s stable /dev/serial/by-id path.")
        result["path"] = path
        result["baud"] = choice(data.get("baud"), (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200), "serial speed")
        if mode == "kenwood":
            result["airbaud"] = choice(data.get("airbaud", 1200), (1200, 9600), "packet rate")
    return result


def atomic(path, content, permissions=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(content)
            out.flush()
            os.fchmod(out.fileno(), permissions)
            os.fsync(out.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def prepare(settings, canonical, folder, runtime, wiring):
    mode = settings["mode"]
    call = canonical.get("mycall", "").upper()
    if not re.fullmatch(r"[A-Z0-9]{3,9}(?:-(?:[1-9]|1[0-5]))?", call):
        raise ValueError("Set a valid callsign in the Winlink account.")
    path = folder / (mode + ".json")
    native = json.loads(path.read_text()) if path.exists() else canonical.copy()
    for key in ("mycall", "secure_login_password", "auxiliary_addresses", "locator"):
        if key in canonical:
            native[key] = canonical[key]
        else:
            native.pop(key, None)
    native.update(listen=[], schedule={}, http_addr="127.0.0.1:8180")
    if mode in ("packet300", "packet1200", "agwpe"):
        native["ax25"] = dict(native.get("ax25", {}), engine="agwpe", rig="", beacon={"every": 0})
        if mode == "agwpe":
            addr, channel = settings["endpoint"], settings["channel"]
        else:
            addr, channel = "127.0.0.1:8312", 0
            method, device, rig = (wiring[k] for k in ("ptt", "device", "rigctld"))
            if method not in ("cat", "vox"):
                raise ValueError("Configure the radio’s PTT method before starting connected packet.")
            rate = 300 if mode == "packet300" else 1200
            lines = [f"ADEVICE {device} {device}", "CHANNEL 0", f"MYCALL {call}", f"MODEM {rate}"]
            if method == "cat":
                lines.append(f"PTT RIG 2 {rig}")
            lines.extend(("AGWPORT 8312", "KISSPORT 0"))
            atomic(runtime / "direwolf.conf", "\n".join(lines) + "\n")
        native["agwpe"] = {"addr": addr, "radio_port": channel}
    elif mode == "xara":
        slot = choice(wiring["index"], range(34), "radio slot")
        port = 21500 + slot*2
        method, device = wiring["ptt"], wiring["device"]
        if method not in ("cat", "vox"):
            raise ValueError("Choose a working PTT method in the radio profile.")
        ptt = "vox"
        if method == "cat":
            if not re.fullmatch(r"127[.]0[.]0[.]1:[0-9]{1,5}", wiring["rigctld"]):
                raise ValueError("The station CAT service is unavailable.")
            ptt = "rigctld:" + wiring["rigctld"]
        bandwidth = settings["bandwidth"]
        native["varahf"] = dict(addr=f"127.0.0.1:{port}", rig="", ptt_ctrl=False, bandwidth=bandwidth)
        flags = ["--call", call, "--hf", str(bandwidth), "--audio", "alsa", "--capture", device,
                 "--playback", device, "--radio", "--ptt", ptt, "--addr", "127.0.0.1",
                 "--port", str(port), "--kiss-port", str(21600+slot)]
        atomic(runtime/"xara.json", json.dumps(flags))
    elif mode in ("varahf", "varafm"):
        native[mode] = {"addr": settings["endpoint"], "rig": "", "ptt_ctrl": False}
        if mode == "varahf":
            native[mode]["bandwidth"] = settings["bandwidth"]
    elif mode == "kenwood":
        native["ax25"] = dict(native.get("ax25", {}), engine="serial-tnc", rig="", beacon={"every": 0})
        native["serial-tnc"] = dict(path=settings["path"], serial_baud=settings["baud"], hbaud=settings["airbaud"], type="kenwood")
    elif mode == "pactor":
        native["pactor"] = dict(path=settings["path"], baudrate=settings["baud"], rig="", custom_init_script="")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    atomic(path, json.dumps(native, indent=2) + "\n")


def main():
    action, file = sys.argv[1:3]
    path = Path(file)
    if action == "xara-run":
        if os.geteuid() == 0:
            raise ValueError("The XARA mail modem requires the station application account.")
        binary = "/opt/dxberry-apps/xara/xara"
        os.execv(binary, [binary, *json.loads(path.read_text())])
    if action == "save":
        value = profile(json.load(sys.stdin))
        atomic(path, json.dumps(value) + "\n", 0o644)
    elif action == "prepare":
        request = json.load(sys.stdin)
        value = profile(request["profile"])
        home, radio, runtime = sys.argv[3:]
        canonical = json.loads((Path(home) / ".config/pat/config.json").read_text())
        prepare(value, canonical, Path(home) / ".config/dxberry-winlink" / radio, Path(runtime), request["wiring"])
        atomic(Path(runtime) / "transport", value["mode"] + "\n")
        return
    else:
        value = profile(json.loads(path.read_text()) if path.exists() else DEFAULT)
    if action in ("save", "get"):
        print(json.dumps(value))
    else:
        raise ValueError("Unknown transport operation.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(str(error))
