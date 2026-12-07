"""Channel detector controls, native transition measurements and receive audio checks."""
import array
import fcntl
import json
import math
import os
import re
import select
import subprocess
import sys
import time

# The signed modem reads these as integers. Defaults and bounds follow its INI parser.
LIMITS = {
    "busy_threshold_db": (10, 3, 40),
    "busy_hysteresis_db": (3, 0, 20),
    "busy_on_debounce_ms": (300, 0, 5000),
    "busy_hang_ms": (1500, 0, 10000),
}
DEFAULTS = dict(busy_detect=True, busy_reseed_on_hop=False, **{k: v[0] for k, v in LIMITS.items()})
NUMBER = rb"([+-]?\d{1,5}(?:\.\d{1,3})?)"
EDGE = re.compile(rb"channel (BUSY|CLEAR) \(floor=" + NUMBER + rb" dB; peak " + NUMBER
                  + rb" dB at (\d{1,5}) Hz, " + NUMBER + rb" dB over the floor; quietest " + NUMBER
                  + rb" dB at (\d{1,5}) Hz; (\d{1,2})/(\d{1,2}) bands over the threshold\)")


def settings(profile):
    return {key: profile[key] for key in DEFAULTS}


def operating_settings(profile):
    # Changes outside this set may wait for an ongoing ARQ session to finish.
    # Keep the detection enable flag in the transmit authorization comparison.
    receiver_settings = (DEFAULTS.keys() - {"busy_detect"}) | {"rx_filter_hz", "revision"}
    return {key: value for key, value in profile.items() if key not in receiver_settings}


def transition(line):
    match = EDGE.search(line)
    if not match:
        return None
    verdict, floor, peak, loudest, excess, quiet, quietest, count, total = match.groups()
    if int(count) > int(total) or not 1 <= int(total) <= 64:
        return None
    return dict(verdict=verdict.decode(), floor_db=float(floor), peak_db=float(peak),
                peak_hz=int(loudest), excess_db=float(excess), quiet_db=float(quiet),
                quiet_hz=int(quietest), bands_over=int(count), bands=int(total))


def audio_levels(raw):
    # Little-endian mono s16 at 8 kHz; score sixteen 150-Hz bands from 300 to
    # 2700 Hz. A 160-sample Hann window gives 50-Hz bins. Goertzel needs no
    # numerical packages and runs only for an operator-requested measurement.
    samples = array.array("h", raw)
    if len(samples) < 160:
        raise ValueError("Too few receive audio samples.")
    if sys.byteorder != "little":
        samples.byteswap()
    size = 160
    window = [.5 - .5 * math.cos(2 * math.pi * i / size) for i in range(size)]
    coefficients = [2 * math.cos(2 * math.pi * k / size) for k in range(6, 54)]
    power = [0.] * 16
    for start in range(0, len(samples) - size + 1, size):
        frame = [v * w for v, w in zip(samples[start:start + size], window)]
        for k, coef in enumerate(coefficients):
            a = b = 0.
            for v in frame:
                a, b = v + coef * a - b, a
            power[k // 3] += max(0., a*a + b*b - coef*a*b)
    peak = max(abs(v) for v in samples)
    rms = math.sqrt(sum(v*v for v in samples) / len(samples))
    strongest = max(power)
    quartile = sorted(power)[len(power)//4]
    return dict(rms_dbfs=round(20 * math.log10(rms / 32768), 1) if rms else None,
                peak_dbfs=round(20 * math.log10(peak / 32768), 1) if peak else None,
                clipped=sum(v in (-32768, 32767) for v in samples), samples=len(samples),
                strongest_band_hz=375 + power.index(strongest)*150 if strongest else None,
                band_spread_db=round(10 * math.log10(strongest/quartile), 1) if quartile else None)


def listening(station):
    try:
        live = json.loads(station.live.read_text())
        if (0 <= time.time() - live["updated"] < 10 and live.get("state") in
            ("Listening", "Monitoring", "Discovery visit") and live.get("keyed") is False
            and not live.get("pending") and not live.get("peer")):
            return live["visit"], live["dial"]
    except (OSError, KeyError, ValueError):
        pass
    raise ValueError("Wait for a listening gateway with no active call before measuring receive audio.")


def sample_audio(station):
    if os.getenv("GW_OWNER") != "mercurygw":
        raise ValueError("Assign this radio to the gateway before measuring its receive audio.")
    with (station.home / "audio-check.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("A receive audio measurement is already running.") from None
        visit, dial = listening(station)
        command = ["parec", "--server=unix:/run/dxberry/audio/" + station.radio + "/native",
                   "--device=" + station.radio.upper() + ".in", "--raw", "--format=s16le",
                   "--rate=8000", "--channels=1", "--latency-msec=120"]
        raw = bytearray()
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            try:
                deadline = time.monotonic() + 6
                while len(raw) < 32000:
                    ready, _, _ = select.select([proc.stdout], [], [], max(0., deadline-time.monotonic()))
                    chunk = os.read(proc.stdout.fileno(), 32000-len(raw)) if ready else b""
                    if not chunk:
                        raise ValueError("No complete two-second sample from this radio's capture device.")
                    raw.extend(chunk)
            finally:
                proc.kill()
        if listening(station) != (visit, dial):
            raise ValueError("The gateway channel changed during the measurement. Try again.")
        return dict(ts=int(time.time()), dial=dial, **audio_levels(raw))
