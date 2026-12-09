#!/usr/bin/python3
"""Control the optional independent receive services from the authenticated station."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

SERVICES = {"openwebrx": ("openwebrx.service", "openwebrx"), "satdump": ("dxberry-satellite.service", "satdump-ui")}


def systemctl(*args):
    return subprocess.run(["systemctl", *args], capture_output=True, text=True, timeout=30)


def status():
    return {key: {"installed": bool(shutil.which(program)), "running": systemctl("is-active", "--quiet", unit).returncode == 0,
                  "autostart": systemctl("is-enabled", "--quiet", unit).returncode == 0}
            for key, (unit, program) in SERVICES.items()}


def update(action, data):
    name = data.get("name")
    if name not in SERVICES:
        raise ValueError("Choose an installed receiver.")
    unit, program = SERVICES[name]
    if not shutil.which(program):
        raise ValueError("Install the receiver from Programs first.")
    if action == "password" and name == "openwebrx":
        password = data.get("password")
        if not isinstance(password, str) or not 12 <= len(password) <= 128 or any(ord(c) < 32 for c in password):
            raise ValueError("Use 12 to 128 printable characters for the receiver password.")
        args = ["runuser", "-u", "openwebrx", "--", "openwebrx", "admin", "--noninteractive"]
        exists = subprocess.run([*args, "hasuser", "admin"], capture_output=True, timeout=15)
        cmd = "resetpassword" if exists.returncode == 0 else "adduser"
        result = subprocess.run([*args, cmd, "admin"], env=dict(os.environ, OWRX_PASSWORD=password),
                                capture_output=True, timeout=15)
    elif action in ("start", "stop", "enable", "disable"):
        result = systemctl(action, unit)
    else:
        raise ValueError("Unknown receiver action.")
    if result.returncode:
        raise ValueError("The receiver operation failed. Check the service journal for details.")


if __name__ == "__main__":
    try:
        if len(sys.argv) != 3 or sys.argv[2] != "--json":
            raise ValueError("Choose a receiver action.")
        if sys.argv[1] in ("hfdl-recordings", "sat-recordings"):
            kind = "hfdl" if sys.argv[1] == "hfdl-recordings" else "satdump"
            if kind == "hfdl":
                if not shutil.which("dumphfdl"):
                    raise ValueError("Install HF spectrum receiver under Programs first.")
                user,home = "dxbapps","/var/lib/dxberry-apps/.local/share/dxberry-hfdl"
            else:
                if systemctl("is-active","--quiet",SERVICES["satdump"][0]).returncode:
                    raise ValueError("Start the satellite desktop to access its recording folder.")
                user,home = "dxbsat","/var/lib/dxberry-satellite"
            os.execv("/usr/sbin/runuser",["runuser","-u",user,"--","/usr/bin/python3",
                     str(Path(__file__).with_name("receiver_recordings.py")),home,kind])
        if sys.argv[1] != "status":
            data = json.loads(sys.stdin.buffer.read(2049))
            if not isinstance(data, dict):
                raise ValueError("Invalid receiver request.")
            update(sys.argv[1], data)
        print(json.dumps(status()))
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)
