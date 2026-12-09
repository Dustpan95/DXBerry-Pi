#!/usr/bin/env python3
"""Exercise three native hm stations over KISS with no Internet path."""
import contextlib
import json
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from channel import Channel, NEIGHBORS

CALLS = ("N0LAB-1", "N0LAB-2", "N0LAB-3")
MESSAGE = "Delivery after a relay restart."


def wait(label, check, timeout=180):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if result := check():
            return result
        time.sleep(0.5)
    raise RuntimeError(f"Timed out waiting for {label}")


class Station:
    def __init__(self, exe, directory, call, tnc):
        self.exe = exe
        self.directory = directory
        self.call = call
        self.tnc = tnc
        self.process = None
        directory.mkdir()
        self.config = directory / "station.toml"
        self.cli("keygen", "--call", call)
        # Trust only the keys created for this bench.
        self.config.write_text('[station]\nkey = "station.key"\n')
        self.identity = self.cli("whoami").strip()

    def cli(self, *argv):
        return subprocess.check_output([self.exe, "--config", self.config, *argv],
                                       cwd=self.directory, text=True)

    def start(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.http = f"127.0.0.1:{s.getsockname()[1]}"
        relay = str(self.call == CALLS[1]).lower()
        self.process = subprocess.Popen([
            self.exe, "--config", self.config, "node", "--no-internet", "--http", self.http,
            "--kiss", f"127.0.0.1:{self.tnc}", "--bitrate", "9600", "--txdelay", "50",
            "--guard", "300", "--beacon-minutes", "1", "--retry-first-secs", "2",
            "--retry-max-secs", "6", "--relay", relay, "--mailbox", relay,
        ], cwd=self.directory, stdout=subprocess.DEVNULL)
        status = wait(f"{self.call} KISS", self.ready, 30)
        assert not status["internet_peers"] and status["internet_listen"] is None and not status["modem"]

    def ready(self):
        if self.process.poll() is not None:
            raise RuntimeError(f"{self.call} exited with {self.process.returncode}")
        try:
            status = self.api("status")
            return status if status["radio"] else None
        except OSError:
            return None

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=5)

    def api(self, path, data=None):
        token = (self.directory / "station.token").read_text().strip()
        req = urllib.request.Request(f"http://{self.http}/api/{path}",
                                     data=json.dumps(data).encode() if data is not None else None,
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as response:
            return json.load(response)

    def messages(self, direction, mid):
        return [m for m in self.api(f"messages?direction={direction}") if m["id"] == mid]


def run(exe, directory, resources):
    channel = Channel()
    stations = []
    for slot, call in enumerate(CALLS):
        st = Station(exe, directory / str(slot), call, channel.endpoint(slot, resources))
        resources.callback(st.stop)
        stations.append(st)
    for st in stations:
        for other in stations:
            if other != st:
                st.cli("trust", "add", other.identity)
    for st in stations:
        st.start()
    a, relay, b = stations

    def neighbors():
        for i, st in enumerate(stations):
            heard = {h["station"] for h in st.api("status")["heard"] if h["key"] == "trusted"}
            if heard != {CALLS[j] for j in NEIGHBORS[i]}:
                return False
        return True

    wait("trusted beacons over adjacent KISS links", neighbors)
    with channel.lock:
        channel.cut = True
    mid = a.api("send", {"to": b.call, "text": MESSAGE, "subject": "Relay recovery"})["id"]
    wait("relay custody at the origin", lambda: any(m["state"] == "InTransit" for m in a.messages("out", mid)))
    assert not b.messages("in", mid)
    relay.stop()
    assert not b.messages("in", mid)
    with channel.lock:
        channel.cut = False
    relay.start()
    wait("signed destination receipt", lambda: any(m["state"] == "Delivered" and m["verified"]
                                                   for m in a.messages("out", mid)), 300)
    received = b.messages("in", mid)
    assert len(received) == 1 and received[0]["verified"] and received[0]["text"] == MESSAGE
    assert set(channel.count) == {(0, 1), (1, 0), (1, 2), (2, 1)}
    print("One verified message and destination receipt survived relay restart. KISS frame counts", dict(channel.count))


if __name__ == "__main__":
    if {p.name for p in pathlib.Path("/sys/class/net").iterdir()} != {"lo"}:
        raise SystemExit("Run in an isolated network namespace with only loopback.")
    with tempfile.TemporaryDirectory() as root, contextlib.ExitStack() as clean:
        run(str(pathlib.Path(sys.argv[1]).resolve()), pathlib.Path(root), clean)
