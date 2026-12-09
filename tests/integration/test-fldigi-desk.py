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
from fldigi_desk import LocalTransport, adjust, change, snapshot
from fldigi_images import operate
from PIL import Image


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


def maritime_text():
    # CCIR 476, 100 baud / 170 Hz. Each character is repeated 280 ms later.
    alphabet = {"D":0x53, "E":0x56, "F":0x1b, "I":0x4d, "L":0x65, "O":0x71,
                "S":0x4b, "T":0x74, " ":0x5c, "\n":0x6c}
    alpha, rep = 0x0f, 0x66
    codes = [0x5a] + [alphabet[ch] for ch in "TEST FIELD TEST\n" * 3]
    slots = [rep, alpha] * 40
    for i, code in enumerate(codes + [0x6a, 0x6a]):
        slots.extend((code, codes[i - 2] if i >= 2 else alpha))
    samples = array.array("h")
    phase = 0
    for slot in slots:
        for bit in range(7):
            delta = 2 * math.pi * (1085 if slot & (1 << bit) else 915) / 8000
            for _ in range(80):
                phase += delta
                samples.append(round(10000 * math.sin(phase)))
    return samples.tobytes()


def receive_chart(rpc, directory):
    # A 120-lines-per-minute IOC 576 chart with alternating vertical bars.
    rpc.modem.set_carrier(1900)
    rpc.main.set_afc(False)
    assert rpc.wefax.set_max_lines(100) == ""
    assert rpc.wefax.start_manual_reception() == ""
    samples = array.array("h")
    phase = 0
    for i in range(4000):
        phase += 2 * math.pi * (1500 if (i // 500) % 2 == 0 else 2300) / 8000
        samples.append(round(10000 * math.sin(phase)))
    subprocess.run(["pacat", "--playback", "--raw", "--rate=8000", "--channels=1", "--format=s16le",
                    "--device=RXBENCH"], input=samples.tobytes() * 112, check=True, timeout=75)
    rows = await_value(lambda: operate(directory, "pictures", {})["images"], timeout=8)
    chart = rows[0]
    with Image.open(directory / "images" / chart["name"]) as picture:
        gray = picture.convert("L")
        decoded_rows = 0
        extrema = []
        for y in range(0, gray.height, max(1, gray.height // 200)):
            values = list(gray.crop((0, y, gray.width, y+1)).getdata())
            low, high = min(values), max(values)
            extrema.append((low, high))
            if high - low < 120:
                continue
            blocks = [sum(values[i:i+12])/12 > (low+high)/2 for i in range(0,gray.width-12,12)]
            changes = sum(a != b for a,b in zip(blocks, blocks[1:]))
            if 6 <= changes <= 10:
                decoded_rows += 1
        print("Received chart", chart["name"], gray.size, "populated rows sampled:", decoded_rows,
              "range:", min(v[0] for v in extrema), max(v[1] for v in extrema), flush=True)
        assert decoded_rows >= 4, "Expected repeated alternating bars in the received chart"
    assert rpc.main.get_trx_state() == "RX"
    print("Native weatherfax decoded a reference chart and the image gallery indexed it.", flush=True)


def operator_trial(rpc, directory):
    from fldigi_operator import database, dispatch
    from datetime import datetime, timezone
    from fldigi_operator import due
    db = database(directory/"operator")
    try:
        station = dispatch(db,"get",{})
        template = dict(station["macros"], CQ="CQ DE {MYCALL} K")
        dispatch(db,"macros",template)
        assert dispatch(db,"get",{})["macros"] == template
        cfg = {"enabled":True, "mode":"RTTY","start":"23:00","end":"02:00"}
        assert due(cfg,datetime(2026,1,1,0,0,tzinfo=timezone.utc))
        assert not due(cfg,datetime(2026,1,1,12,0,tzinfo=timezone.utc))
        rpc.main.rx_tx()
        packet = {"id":"12"*16,"text":"DE TEST TEST"}
        dispatch(db,"send",packet,rpc,True)
        await_value(lambda: rpc.main.get_trx_state()=="TX", timeout=4)
        await_value(lambda: rpc.main.get_trx_state()=="RX", timeout=12)
        dispatch(db,"send",packet,rpc,True)
        assert rpc.main.get_trx_state()=="RX"
        packet = {"id":"34"*16,"text":"TEST "*38}
        dispatch(db,"send",packet,rpc,True)
        await_value(lambda: rpc.main.get_trx_state()=="TX", timeout=4)
        dispatch(db,"stop",{},rpc,True)
        await_value(lambda: rpc.main.get_trx_state()=="RX", timeout=5)
        print("Native RTTY returned to RX after draining and after an operator stop. Duplicate requests remained idle.", flush=True)
    finally:
        db.close()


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
                for mode in ("MFSK16", "WEFAX576", "NAVTEX", "SITORB", "RTTY"):
                    print(f"Switching from {rpc.modem.get_name()} to {mode}", flush=True)
                    info = change(rpc, {"mode": mode, "current": rpc.modem.get_name()})
                    assert info["mode"] == mode and info["state"] == "RX", info
                    if mode == "WEFAX576":
                        receive_chart(rpc, directory)
                    elif mode == "SITORB":
                        rpc.modem.set_carrier(1000)
                        rpc.main.set_squelch(False)
                        rpc.main.set_afc(False)
                        rpc.main.set_reverse(False)
                        subprocess.run(["pacat", "--playback", "--raw", "--rate=8000", "--channels=1",
                                        "--format=s16le", "--device=RXBENCH"], input=maritime_text(),
                                       check=True, timeout=35)
                        await_value(lambda: "FIELD TEST" in snapshot(rpc)["text"], timeout=6)
                        assert rpc.main.get_trx_state() == "RX"
                        print("Decoded a CCIR 476 SITOR-B bulletin from reference audio.", flush=True)
                for payload in ({"mode": "RTTY", "current": "WEFAX288"}, {"mode": "EXEC", "current": "RTTY"}):
                    try:
                        change(rpc, payload)
                    except ValueError:
                        pass
                    else:
                        raise RuntimeError("Invalid or stale mode change accepted")
                values = snapshot(rpc)["rtty"]["values"]
                for key, value in (("afc",False),("squelch",True),("level",37),("reverse",True),("carrier",1575),
                                   ("reverse",False),("squelch",False),("carrier",1500)):
                    state = adjust(rpc, dict(key=key,value=value,previous=values[key]))
                    values = state["rtty"]["values"]
                    assert values[key] == value and state["state"] == "RX"
                try:
                    adjust(rpc, dict(key="carrier",value=1600,previous=1575))
                except ValueError:
                    pass
                else:
                    raise AssertionError("A stale control overwrote the current audio tuning")
                rpc.main.set_squelch(False)
                rpc.main.set_reverse(False)
                subprocess.run(["pacat", "--playback", "--raw", "--rate=8000", "--channels=1", "--format=s16le",
                                "--device=RXBENCH"], input=rtty(), check=True, timeout=45)
                await_value(lambda: "DXB TEST" in snapshot(rpc)["text"], timeout=10)
                assert rpc.main.get_trx_state() == "RX"
                operator_trial(rpc, directory)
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
