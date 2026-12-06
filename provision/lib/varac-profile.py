"""Apply DXBerry-owned VarAC modem settings before the client opens its INI."""
import os
import re
import sys
import tempfile
from pathlib import Path


def update_ini(text, settings):
    newline = "\r\n" if "\r\n" in text or not text else "\n"
    lines = text.splitlines(keepends=True)
    for section, values in settings.items():
        start = next((i for i, line in enumerate(lines)
                      if line.strip().casefold() == f"[{section}]".casefold()), None)
        if start is None:
            if lines and not lines[-1].endswith("\n"):
                lines[-1] += newline
            start = len(lines)
            lines.append(f"[{section}]{newline}")
        end = next((i for i in range(start + 1, len(lines))
                    if lines[i].lstrip().startswith("[")), len(lines))
        pending = dict(values)
        for i in range(start + 1, end):
            key, sep, _ = lines[i].partition("=")
            for name in list(pending):
                if sep and key.strip().casefold() == name.casefold():
                    lines[i] = f"{key}={pending.pop(name)}{newline}"
                    break
        if pending and not lines[end - 1].endswith("\n"):
            lines[end - 1] += newline
        lines[end:end] = [f"{k}={v}{newline}" for k, v in pending.items()]
    return "".join(lines)


def save(path, data):
    if path.exists() and path.read_bytes() == data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def configure(folder, call, grid, mode, endpoint):
    ini = folder / "VarAC.ini"
    marker = folder / ".dxberry-modem-mode"
    raw = ini.read_bytes() if ini.exists() else b""
    bom = b"\xef\xbb\xbf"
    text = raw.removeprefix(bom).decode("utf-8")
    settings = {
        "MY_INFO": {"Mycall": call},
        "RIG_CONTROL": {"RigPTTControlType": "NONE"},
        "VARAHF_CONFIG": {"VaraModemType": "VaraHF", "VarahfMainHost": "127.0.0.1",
                          "VarahfMainPort": "8300", "VarahfMainKissPort": "8100",
                          "VarahfLaunchOnModemConnect": "OFF"},
    }
    settings["RIG_CONTROL"]["RigFreqControlType"] = "NONE"
    if endpoint:
        host, port = endpoint.split(":")
        if host != "127.0.0.1" or not port.isdecimal() or not 1 <= int(port) <= 65535:
            raise ValueError("Invalid radio CAT endpoint")
        settings["RIG_CONTROL"]["RigFreqControlType"] = "HAMLIB-RIGCTLD"
        settings["RIG_HAMLIB_CONFIG"] = {"HamlibRigctldHost": host, "HamlibRigctldPort": port}
    if re.fullmatch(r"[A-R]{2}[0-9]{2}(?:[A-X]{2})?", grid.upper()):
        settings["MY_INFO"]["MyLocator"] = grid.upper()
    # Keep an operator's temporary Disable PTT choice between starts in the same TX mode.
    if mode == "receive" or not marker.exists() or marker.read_text() != mode:
        settings["QSO"] = {"DisablePTT": "ON" if mode == "receive" else "OFF"}
    result = update_ini(text, settings).encode("utf-8")
    save(ini, (bom if raw.startswith(bom) else b"") + result)
    save(marker, mode.encode())


if __name__ == "__main__":
    configure(Path(sys.argv[1]), *sys.argv[2:])
