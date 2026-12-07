#!/usr/bin/env python3
import asyncio
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "provision/lib"))
import mercury_gateway as gateway
from mercury_gateway_bridge import ptt_value
from mercury_gateway_host import Host, MODULATION, dial_ok, ini, tune


class Writer:
    def __init__(self):
        self.output = bytearray()

    def write(self, data):
        self.output.extend(data)

    async def drain(self):
        pass


class GatewayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.st = gateway.Station("bench", base / "home", base / "run")
        self.st.runtime.mkdir(parents=True)
        self.c = dict(gateway.DEFAULT, callsign="W1XYZ", grid="FN31", frequency=10135000)

    def test_defaults_are_silent_and_separate(self):
        self.assertFalse(self.st.read()["answer"])
        self.assertFalse(self.st.read()["beacon"])
        self.assertEqual(self.st.read()["frequency"], 0)
        conf = ini(self.c)
        for item in ("mode = off", "method = none", "enable = false", "busy_detect = true", "ui_enabled = false"):
            self.assertIn(item, conf)

    def test_hardware_and_beacon_interlocks(self):
        for change, capable, ptt in [({"answer": True}, True, False), ({"beacon": True}, True, True),
                   ({"beacon": True, "answer": True}, False, True), ({"grid": "NN99\n[crypto]"}, True, True),
                   ({"frequency": True}, True, True), ({"end": "17:00"}, True, True)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                gateway.validate(dict(self.c, **change), capable, ptt)
        self.assertTrue(gateway.validate(dict(self.c, answer=True, beacon=True), True, True)["beacon"])
        binary = self.st.home / "modem"
        binary.write_bytes(b"beacon:enable\0")
        self.assertFalse(gateway.supports_beacon(binary))
        binary.write_bytes(b"beacon:enable\0beacon:interval_s\0beacon:grid\0beacon:frequency_hz\0")
        self.assertTrue(gateway.supports_beacon(binary))

    def test_profile_survives_restart_and_detects_stale_save(self):
        self.st.save(self.c, False, False)
        again = gateway.Station("bench", self.st.home.parent, self.st.runtime.parent)
        self.assertEqual(again.read()["frequency"], self.c["frequency"])
        with self.assertRaisesRegex(ValueError, "another window"):
            again.save(self.c, False, False)

    def test_local_time_with_overnight_and_dst_fold(self):
        c = dict(self.c, timezone="America/Chicago", start="22:00", end="02:00")
        for hour, expected in ((6, True), (7, True), (8, False), (15, False)):
            self.assertEqual(gateway.in_schedule(c, dt.datetime(2026, 11, 1, hour, tzinfo=dt.timezone.utc)), expected)

    def test_keying_interlock_recognizes_hamlib_variants(self):
        for wire in (b"T 1\n", b"+\\set_ptt VFOA 1\n", b";T 2\n"):
            self.assertTrue(ptt_value(wire))
        self.assertFalse(ptt_value(b"T 0\n"))
        self.assertIsNone(ptt_value(b"t\n"))

    def test_confirmed_ptt_dial_and_simplex(self):
        with patch("mercury_gateway_host.rig", return_value=["1"]) as cat, self.assertRaises(ValueError):
            tune(dict(self.c, answer=True))
        cat.assert_called_once_with("t")
        with patch("mercury_gateway_host.rig", side_effect=[[str(self.c["frequency"])], ["USB", "2400"], ["1", "VFOB"]]), self.assertRaises(ValueError):
            dial_ok(dict(self.c, answer=True))

    def host(self, **fields):
        h = Host(self.st, dict(self.c, **fields))
        h.ready = True
        h.data, h.control = Writer(), Writer()
        return h

    def test_addressed_inbound_messages_and_statistics(self):
        h = self.host(answer=True, posts=True)
        h.on_control("CONNECTED K2ABC W1XYZ 500")
        h.on_data(b"POST Test bu")
        h.on_data(b"lletin\r\nREAD 1\r")
        self.assertIn(b"K2ABC: Test bulletin", h.data.output)
        h.on_control("SN -4.3")
        h.on_control("BITRATE (110) 152 BPS")
        asyncio.run(self.log_sample(h))
        h.on_control("DISCONNECTED")
        row = self.st.report()["history"][0]
        self.assertEqual(row["stats"]["modulation"], MODULATION[110])
        self.assertEqual(row["stats"]["bps"], 152)
        self.assertEqual(row["stats"]["disconnect_retries"], 1)
        self.assertEqual(row["stats"]["repeat_requests"], 1)
        self.assertEqual(row["stats"]["snr"], -4.3)
        self.assertEqual(row["result"], "Disconnected")

    async def log_sample(self, h):
        rd = asyncio.StreamReader()
        rd.feed_data(b"[DEBUG] Disconnect tx retry=3\n[DEBUG] rx round lv=5 unheard: asking again\n")
        rd.feed_eof()
        await h.diagnostics(rd)

    def test_bounded_and_addressed_only(self):
        h = self.host(answer=True)
        h.on_data(b"POST idle\r")
        self.assertFalse(h.data.output)
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            h.on_control("CONNECTED K2ABC W3XYZ 500")
        h.on_control("CONNECTED K2ABC W1XYZ 500")
        h.on_data(b"POST hello\r")
        self.assertFalse(self.st.report()["posts"])
        h.on_data(b"A" * 201)
        self.assertEqual(h.control.output, b"DISCONNECT\r")
        with self.assertRaises(ValueError):
            self.host().on_control("CONNECTED K2ABC W1XYZ 500")

    def test_discovery_does_not_transmit(self):
        h = self.host()
        h.on_control("MONITOR DATAC16 STATION LAYOUT=2 CALL=K2ABC FREQ=7102500 GRID=CM87 BW=2300 SNR=-4.5")
        h.on_control("CQFRAME K2ABC 500")
        h.on_control("MONITOR DATAC16 STATION CALL=<invalid> FREQ=1 BW=500")
        self.assertEqual(len(self.st.report()["heard"]), 2)
        self.assertEqual(self.st.report()["heard"][0]["call"], "K2ABC")
        self.assertFalse(h.data.output or h.control.output)

    def test_tnc_setup_acknowledges_every_command(self):
        async def check(answer, replies):
            h = self.host(answer=answer)
            h.ready = False
            rd = asyncio.StreamReader()
            rd.feed_data(replies)
            rd.feed_eof()
            await h.startup(rd)
            return h.control.output.decode().splitlines()
        self.assertNotIn("LISTEN ON", asyncio.run(check(False, b"OK\r" * 5)))
        self.assertEqual(asyncio.run(check(True, b"OK\r" * 6))[-1], "LISTEN ON")
        with self.assertRaisesRegex(ValueError, "MYCALL"):
            asyncio.run(check(True, b"OK\rWRONG\r"))


if __name__ == "__main__":
    unittest.main()
