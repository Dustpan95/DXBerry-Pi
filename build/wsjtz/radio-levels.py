"""Apply a station launch profile through the assigned, local Hamlib service."""
import os
import re
import socket
import sys
import time


def apply(settings, target, endpoint):
    if not re.fullmatch(r"127\.0\.0\.1:[0-9]{1,5}", endpoint):
        raise ValueError("Missing per-radio rigctld endpoint")
    levels = []
    for field in settings.split(","):
        match = re.fullmatch(r"(RFPOWER|RF|AF|SQL|PREAMP|ATT)=(\d{1,3})", field)
        if not match or int(match[2]) > 100:
            raise ValueError("Invalid radio level")
        levels.append((match[1], int(match[2]) if match[1] in ('PREAMP', 'ATT') else int(match[2]) / 100))

    port = int(endpoint.rsplit(":", 1)[1])
    with socket.create_connection(("127.0.0.1", port), timeout=3) as sock, sock.makefile("rb") as replies:
        def rig(*args):
            sock.sendall((" ".join(args) + "\n").encode("ascii"))
            reply = replies.readline(128).decode("ascii").strip()
            if not reply or (reply.startswith("RPRT") and reply != "RPRT 0"):
                raise ValueError(f"Hamlib refused {args[0]}: {reply or 'connection closed'}")
            if args[0] == "L" and reply != "RPRT 0":
                raise ValueError("Hamlib did not acknowledge the radio level")
            return reply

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
            if key in ("PREAMP", "ATT"):
                if reading != value:
                    raise ValueError(f"{key} requested {value} dB, radio reported {reading:g} dB")
                print(f"{key} confirmed at {reading:g} dB", flush=True)
                continue
            if not abs(reading - value) <= 0.011:
                raise ValueError(f"{key} requested {value:.0%}, radio reported {reading:.0%}")
            print(f"{key} confirmed at {reading:.0%}", flush=True)

if __name__ == "__main__":
    try:
        apply(sys.argv[1], int(sys.argv[2]), os.environ.get("RIGCTLD", ""))
    except (OSError, ValueError) as error:
        sys.exit(str(error))
