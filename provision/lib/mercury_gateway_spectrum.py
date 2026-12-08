"""Read the modem's native FFT in its private namespace for the operator's meter."""
import asyncio
from collections import deque
import math
import struct
import time

PORT = 10000
HEADER = struct.Struct("<4sHH")


def passband(frame):
    """Return native 150 Hz band powers and centres as in Mercury channel_busy.c."""
    if len(frame) < HEADER.size:
        return []
    magic, bins, rate = HEADER.unpack_from(frame)
    if magic != b"YRCM" or not 64 <= bins <= 4096 or rate < 5400 or len(frame) != HEADER.size + 4*bins:
        return []
    hz = rate / (2*bins)
    first, last = int(300/hz), min(bins-1, int(2700/hz))
    width = max(1, int(150/hz + .5))
    levels = struct.unpack_from(f"<{bins}f", frame, HEADER.size)
    bands = []
    for start in range(first, last+1, width):
        part = levels[start:min(start+width, last+1)]
        if not all(math.isfinite(x) and -1000 <= x <= 300 for x in part):
            return []
        power = sum(10**(x/10) for x in part) / len(part)
        bands.append((10*math.log10(power + 1e-30), round((start + (len(part)-1)/2)*hz)))
    return bands


class SpectrumMeter:
    def __init__(self):
        self.history = deque(maxlen=60)
        self.reset("Connecting to modem spectrum")

    def reset(self, reason):
        self.floor = None
        self.anchored = False
        self.reading = None
        self.reason = reason
        self.last_frame = None

    def anchor(self, floor):
        self.floor = floor
        self.anchored = True

    def update(self, frame, busy, now, stamp):
        bands = passband(frame)
        if not bands:
            return
        peak, freq = max(bands)
        if peak < -180:  # Mercury ignores digital silence when learning its floor.
            self.reading = None
            self.reason = "No receive audio · digital silence"
            return
        candidate = sorted(value for value, _ in bands)[len(bands)//4]
        if not self.anchored:
            # Before a measured transition the modem's internal floor is unknown.
            # Use the current quieter bands. A slow tracker seeded from startup
            # silence can otherwise stay tens of dB below the real noise.
            self.floor = candidate
        else:
            # Mercury's asymmetric lower-quartile tracker runs at up to 20 Hz.
            # Account for publisher frames skipped between observations.
            weight = .20 if candidate < self.floor else .0006 if busy else .003
            steps = max(1, min(10, (now-self.last_frame)*20)) if self.last_frame is not None else 1
            self.floor += (1-(1-weight)**steps)*(candidate-self.floor)
        self.last_frame = now
        excess = round(peak-self.floor, 1)
        self.reading = dict(ts=stamp, floor_db=round(self.floor,1), peak_db=round(peak,1),
                            peak_hz=freq, excess_db=excess, anchored=self.anchored)
        self.reason = None
        second = int(stamp)
        if self.history and self.history[-1][0] == second:
            self.history[-1][1] = max(self.history[-1][1], excess)
        else:
            self.history.append([second, excess])

    def snapshot(self):
        if self.reading and time.monotonic()-self.last_frame > 3:
            return {"reason": "Modem spectrum stopped updating"}
        if not self.reading:
            return {"reason": self.reason}
        return dict(self.reading, history=list(self.history))


async def watch(host):
    meter = host.meter
    try:
        from websockets.legacy.client import connect
        from websockets.exceptions import WebSocketException
    except ImportError:
        meter.reset("Spectrum reader missing. Update Mercury HF Gateway in Programs.")
        await asyncio.Future()
    while True:
        try:
            # serve() requires a loopback-only network namespace. Never proxy
            # this bidirectional upstream UI to the console or send it commands.
            async with connect(f"ws://127.0.0.1:{PORT}/websocket", open_timeout=3,
                               compression=None, max_queue=4, max_size=65536,
                               ping_interval=None, close_timeout=1) as ws:
                meter.reset("Waiting for the first receive spectrum")
                resume = time.monotonic()+1
                while True:
                    frame = await asyncio.wait_for(ws.recv(), 4)
                    if not isinstance(frame, bytes):
                        continue
                    now = time.monotonic()
                    if not host.receiving():
                        meter.reset("Paused during radio activity")
                        resume = now+1
                    elif now >= resume:
                        meter.update(frame, host.channel_busy, now, time.time())
        except (OSError, TimeoutError, WebSocketException):
            meter.reset("Modem spectrum unavailable · reconnecting")
            await asyncio.sleep(2)
