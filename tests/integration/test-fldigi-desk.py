"""Run the narrow desk API against a real Debian fldigi session on an isolated display."""
import array
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from xmlrpc.client import ServerProxy

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "provision/lib"))
from fldigi_desk import LocalTransport, change, snapshot


def await_value(read, timeout=45):
    limit = time.monotonic() + timeout
    while time.monotonic() < limit:
        try:
            value = read()
            if value:
                return value
        except OSError:
            pass
        time.sleep(.25)
    raise RuntimeError("Timed out waiting for fldigi")


def rtty():
    # ITA2 asynchronous frames at 45.45 baud, 170 Hz shift and 1.5 stop bits.
    letters = "\0E\nA SIU\rDRJNFCKTZLWHYPQOBG\x1bMXV\x1f"
    frames = [(1, 70)]
    for char in ("\x1fRYRY DXB TEST RYRY\r\n" * 6):
        code = letters.index(char)
        frames += [(0, 1)] + [((code >> bit) & 1, 1) for bit in range(5)] + [(1, 1.5)]
    frames.append((1, 40))
    data = array.array("h")
    phase = end = 0
    for mark, duration in frames:
        end += duration * 8000 / 45.45
        delta = 2 * math.pi * (1585 if mark else 1415) / 8000
        for _ in range(round(end) - len(data)):
            phase += delta
            data.append(round(10000 * math.sin(phase)))
    return data.tobytes()


def run():
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        config = (ROOT / "tests/fixtures/apps/fldigi_def.xml").read_text()
        config = config.replace("<AUDIOIO>3", "<AUDIOIO>2")
        (directory / "fldigi_def.xml").write_text(config)
        app = subprocess.Popen(["fldigi", "--config-dir", temp + "/"], cwd=temp)
        try:
            with ServerProxy("http://127.0.0.1:7362/RPC2", use_builtin_types=True,
                             transport=LocalTransport(use_builtin_types=True)) as rpc:
                first = await_value(lambda: snapshot(rpc))
                assert {"RTTY", "WEFAX576", "MFSK16"} <= set(first["choices"]), first
                await_value(lambda: rpc.main.get_trx_state() == "RX")
                for mode in ("MFSK16", "WEFAX576", "RTTY"):
                    print(f"Switching from {rpc.modem.get_name()} to {mode}", flush=True)
                    info = change(rpc, {"mode": mode, "current": rpc.modem.get_name()})
                    assert info["mode"] == mode and info["state"] == "RX", info
                for payload in ({"mode": "RTTY", "current": "WEFAX288"}, {"mode": "EXEC", "current": "RTTY"}):
                    try:
                        change(rpc, payload)
                    except ValueError:
                        pass
                    else:
                        raise RuntimeError("Invalid or stale mode change accepted")
                rpc.modem.set_carrier(1500)
                rpc.main.set_squelch(False)
                rpc.main.set_reverse(False)
                subprocess.run(["pacat", "--playback", "--raw", "--rate=8000", "--channels=1", "--format=s16le",
                                "--device=RXBENCH"], input=rtty(), check=True, timeout=45)
                await_value(lambda: "DXB TEST" in snapshot(rpc)["text"], timeout=10)
                assert rpc.main.get_trx_state() == "RX"
                print("Decoded ITA2 RTTY from audio, selected WEFAX and MFSK, and preserved RX.")
        except Exception:
            for log in directory.rglob("status_log.txt"):
                print(log.read_text(errors="replace")[-5000:], flush=True)
            subprocess.run(["xwininfo", "-root", "-tree"], check=False)
            raise
        finally:
            app.terminate()
            try:
                app.wait(4)
            except subprocess.TimeoutExpired:
                app.kill()
                app.wait()


if __name__ == "__main__":
    run()
