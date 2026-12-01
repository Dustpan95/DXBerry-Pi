"""A local MQTT 5 broker, real station worker, and a recording radio command."""
from datetime import datetime
import importlib.util
import json
import multiprocessing
from pathlib import Path
import queue
import socket
import subprocess
import tempfile
import threading
import time
from unittest.mock import patch
from zoneinfo import ZoneInfo

import paho.mqtt.client as mqtt

spec = importlib.util.spec_from_file_location("automation", "provision/lib/automation.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


def wait_until(check):
    for _ in range(100):
        if check():
            return
        time.sleep(.1)
    raise AssertionError("Timed out waiting for " + repr(check))


def main(root):
    a.STATE = root
    a.RADIO = str(root / "radio")
    log = root / "calls"
    Path(a.RADIO).write_text('#!/bin/sh\necho "$*" >> "' + str(log) + '"\n')
    Path(a.RADIO).chmod(0o755)
    (root / "radios.json").write_text(json.dumps({"radios": {"test": {"owner": "wsjtz", "cat": {}, "rig": {}}}}))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    conf = root / "mosquitto.conf"
    conf.write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\npersistence false\n")
    cfg = a.checked(dict(revision=0, mqtt=True, host="127.0.0.1", port=port, tls=False,
                         prefix="bench", timezone="America/Chicago"), a.defaults())
    folded = datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo("America/Chicago"))
    plan = dict(cfg, start="01:30", power_on=True, start_date="2026-11-01")
    assert list(a.due(plan, folded)) == list(a.due(plan, folded.replace(fold=1))) == [
        ("timer/start/2026-11-01/01:30", "power_on_start")]
    assert not list(a.due(plan, folded.replace(day=2)))
    assert list(a.due(dict(cfg, stop="01:30", power_off=True), folded))[0][1] == "stop_power_off"
    with patch.object(a.subprocess, "run"):
        view = a.save("test", dict(cfg, revision=0, username="tester", password="sample"))
    assert view["password_saved"] and "password" not in view["config"]
    with a.database("test") as db:
        a.put(db, "config", cfg)
    # A station upgraded from an older release keeps its broker and timers.
    with a.database("test") as db:
        legacy = dict(cfg, stop="16:00")
        for field in ("startup_mode", "band", "digital_mode", "levels"):
            del legacy[field]
        a.put(db, "config", legacy)
    assert a.public("test")["config"]["startup_mode"] == "manual"
    assert a.public("test")["config"]["levels"] == {}
    a.PROFILE_CAPABILITY = root / "operating-profile"
    a.PROFILE_CAPABILITY.touch()
    caps = {"RFPOWER": {"min": 5, "max": 100, "label": "RF output power"}}
    with patch.object(a, "radio_levels", return_value=caps), patch.object(a.subprocess, "run"):
        profile = dict(revision=1, digital_mode="FT4", band="20m", levels={"RFPOWER": 25})
        for bad in ({"band": "unknown"}, {"digital_mode": "unknown"}, {"levels": {"SQL": 4}},
                    {"levels": {"RFPOWER": True}}, {"levels": {"RFPOWER": 1}}):
            try:
                a.save("test", {**profile, **bad})
            except ValueError:
                pass
            else:
                raise AssertionError("Accepted invalid profile")
        assert a.save("test", profile)["config"]["levels"] == {"RFPOWER": 25}
        assert a.public("test")["config"]["band"] == "20m"
        with a.database("test") as db:
            a.put(db, "config", legacy)
    a.STARTUP_CAPABILITY = root / "startup-modes"
    with patch.object(a.subprocess, "run"):
        try:
            a.save("test", dict(revision=1, startup_mode="auto-call"))
        except ValueError as error:
            assert "Update WSJT-Z" in str(error)
        else:
            raise AssertionError("Old package accepted an unsupported startup mode")
        a.STARTUP_CAPABILITY.write_text("auto-call\nauto-cq\n")
        for revision, mode in enumerate(("auto-call", "auto-cq", "manual"), 1):
            view = a.save("test", dict(revision=revision, startup_mode=mode))
            assert view["config"]["startup_mode"] == mode and view["config"]["stop"] == "16:00"
    with a.database("test") as db:
        a.put(db, "config", cfg)
    with subprocess.Popen(["mosquitto", "-c", str(conf)], stderr=subprocess.DEVNULL) as mosq:
        worker = None
        observer = mqtt.Client(protocol=mqtt.MQTTv5)
        replies = queue.Queue()
        ready = threading.Event()
        observer.on_connect = lambda cl, *args: cl.subscribe("bench/test/result", 1)
        observer.on_subscribe = lambda *args: ready.set()
        observer.on_message = lambda cl, ud, msg: replies.put(json.loads(msg.payload))
        def listener():
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.2):
                    return True
            except OSError:
                return False
        def send(ident, action, retain=False):
            observer.publish("bench/test/command", json.dumps(dict(id=ident, action=action)),
                             qos=1, retain=retain).wait_for_publish(timeout=3)
        try:
            wait_until(listener)
            observer.connect("127.0.0.1", port)
            observer.loop_start()
            assert ready.wait(4)
            send("stale", "start", retain=True)
            worker = multiprocessing.get_context("fork").Process(target=a.serve, args=("test",))
            worker.start()
            wait_until(lambda: a.public("test")["broker"] == "Connected")
            send("live-retained", "start", retain=True)
            send("one", "stop")
            first = replies.get(timeout=8)
            assert first["ok"] and first["id"] == "one", first
            send("one", "stop")
            assert replies.get(timeout=5) == first
            send("two", "radio_off")
            assert replies.get(timeout=5)["ok"] is False
            with a.database("test") as db:
                a.put(db, "config", dict(cfg, revision=2, mqtt=False, start=datetime.now(
                    ZoneInfo(cfg["timezone"])).strftime("%H:%M")))
            wait_until(lambda: a.public("test")["broker"] == "Off")
            wait_until(lambda: len(log.read_text().splitlines()) == 2)
            assert log.read_text().splitlines() == ["automate test stop --json", "automate test start --json"]
            assert a.public("test")["last"]["source"] == "timer"
        finally:
            if worker is not None:
                worker.terminate()
                worker.join(3)
            observer.disconnect()
            observer.loop_stop()
            mosq.terminate()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        main(Path(temp))
    print("Passed MQTT delivery, permission, replay, timer and settings checks")

