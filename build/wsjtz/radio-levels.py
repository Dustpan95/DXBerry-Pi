"""Apply a station launch profile through the assigned, local Hamlib service."""
import os
import re
import subprocess
import sys
import time


def apply(settings, target, endpoint):
    if not re.fullmatch(r"127\.0\.0\.1:[0-9]{1,5}", endpoint):
        raise ValueError("Missing per-radio rigctld endpoint")
    levels = []
    for field in settings.split(","):
        match = re.fullmatch(r"(RFPOWER|RF|AF|SQL)=(\d{1,3})", field)
        if not match or int(match[2]) > 100:
            raise ValueError("Invalid radio level")
        levels.append((match[1], int(match[2]) / 100))

    def rig(*args):
        result = subprocess.run(["rigctl", "-m", "2", "-r", endpoint, *args], check=True,
                                capture_output=True, timeout=3, text=True)
        return result.stdout.strip()

    # WSJT-Z may still be processing an asynchronous frequency change.
    deadline = time.monotonic() + 15
    while target and abs(float(rig("f")) - target) > 1:
        if time.monotonic() >= deadline:
            raise ValueError("Radio did not reach the selected working frequency")
        time.sleep(0.25)
    for key, value in levels:
        if rig("t") != "0":
            raise ValueError("Radio must be receiving to apply startup levels")
        rig("L", key, str(value))
        reading = float(rig("l", key))
        if not abs(reading - value) <= 0.011:
            raise ValueError(f"{key} requested {value:.0%}, radio reported {reading:.0%}")
        print(f"{key} confirmed at {reading:.0%}", flush=True)


if __name__ == "__main__":
    try:
        apply(sys.argv[1], int(sys.argv[2]), os.environ.get("RIGCTLD", ""))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
