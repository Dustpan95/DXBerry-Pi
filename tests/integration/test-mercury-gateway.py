#!/usr/bin/env python3
import array
import asyncio
import math
import time
import datetime as dt
import json
import sys
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "provision/lib"))
import mercury_gateway as gateway
import mercury_gateway_detector as detector
import mercury_gateway_spectrum as spectrum
import mercury_gateway_discovery as discovery
from mercury_gateway_bridge import ptt_value
from mercury_gateway_host import DialMismatch, Host, MODULATION, dial_ok, ini, require_dial, supervise, tune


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

    def test_keyboard_session_and_interlocks(self):
        c = self.st.save(dict(self.c, answer=True, posts=True), False, True)
        h = Host(self.st, c)
        h.data, h.control = Writer(), Writer()
        h.ready, h.state = True, "Listening"

        def idle():
            h.stats["queued_bytes"] = 0
            h.buffer_at = time.monotonic()
            h.activity = h.buffer_at - 10

        def operate(action, **kwargs):
            payload = dict(visit=h.visit, session=h.keyboard.session, action=action)
            return asyncio.run(h.keyboard.handle(dict(payload, **kwargs)))

        idle()
        with self.assertRaisesRegex(ValueError, "clear-channel"):
            operate("call", peer="K2ABC")
        h.on_control("BUSY ON")
        with self.assertRaisesRegex(ValueError, "busy"):
            operate("call", peer="K2ABC")
        h.on_control("BUSY OFF")
        idle()
        with self.assertRaisesRegex(ValueError, "callsign"):
            operate("call", peer="K2ABC\rTUNE")
        with patch("mercury_gateway_host.dial_ok", return_value=True), patch("mercury_gateway_host.rig", return_value=["1"]):
            with self.assertRaisesRegex(ValueError, "channel changed"):
                operate("call", peer="K2ABC")
        self.assertEqual(h.control.output, b"")
        with patch("mercury_gateway_host.dial_ok", return_value=True), patch("mercury_gateway_host.rig", return_value=["0"]):
            operate("call", peer="K2ABC")
        self.assertEqual(h.control.output, b"CONNECT W1XYZ K2ABC\r")
        h.on_control("CONNECTED W1XYZ K2ABC 500")
        token = h.keyboard.session
        for _ in range(2):
            operate("send", body="First line", id="1"*32)
        self.assertEqual(h.data.output, b"First line\n")
        h.on_data(b"POST Never publish this\r\n")
        self.assertFalse(self.st.report()["posts"])
        self.assertIn(("rx", "POST Never publish this"), h.keyboard.lines)
        operate("end")
        h.on_control("DISCONNECTED")
        self.assertEqual(h.state, "Listening")
        h.on_control("CONNECTED K3XYZ W1XYZ 500")
        h.on_data(b"CHAT\r")
        self.assertIn("requested", h.keyboard.notice)
        with self.assertRaisesRegex(ValueError, "session changed"):
            operate("send", session=token, body="stale", id="1"*32)
        operate("join")
        h.on_data(b"LIST\n")
        self.assertEqual(h.keyboard.lines[-1], ("rx", "LIST"))
        operate("send", body="Hello", id="2"*32)
        h.on_control("DISCONNECTED")
        self.assertTrue(h.ready)
        self.assertFalse(h.keyboard.active)
        self.assertEqual([r["stats"]["direction"] for r in self.st.report()["history"]], ["inbound","outbound chat"])

    def test_disconnect_holds_transmit_status_until_radio_release(self):
        h = self.host(answer=True, probes=True)
        h.on_control("CONNECTED K2ABC W1XYZ 500")
        h.on_control("PTT ON")
        h.on_control("DISCONNECTED")
        live = self.st.report()["live"]
        self.assertEqual(live["state"], "Transmitting")
        self.assertTrue(live["keyed"])
        self.assertFalse(live["can_probe"])
        self.assertEqual(live["keyboard"]["unavailable"], "Transmitting")
        self.assertFalse(h.receiving())

        async def release():
            reader = asyncio.StreamReader()
            reader.feed_data(b"PTT OFF\r")
            reader.feed_eof()
            await h.controls(reader)

        with patch("mercury_gateway_host.rig", return_value=["1"]):
            with self.assertRaisesRegex(ValueError, "idle radio"):
                asyncio.run(release())
        self.assertTrue(self.st.report()["live"]["keyed"])
        with patch("mercury_gateway_host.rig", return_value=["0"]):
            with self.assertRaises(asyncio.IncompleteReadError):
                asyncio.run(release())
        live = self.st.report()["live"]
        self.assertFalse(live["keyed"])
        self.assertEqual(live["state"], "Listening")

    def test_unanswered_call_stops_modem_instead_of_draining_long_frame(self):
        for probe in (False, True):
            with self.subTest(probe=probe):
                h = self.host(answer=True, probes=probe)
                h.keyboard.active = not probe
                h.probe = {"call": "K2ABC"} if probe else None
                h.peer = "K2ABC"
                h.started = time.monotonic() - 61
                h.stats = dict(connected=False, rx_bytes=0, tx_bytes=0, link_bandwidth=500)
                h.begin_contact("Calling")
                h.on_control("PTT ON")
                with patch.object(self.st, "read", return_value=h.profile), patch("asyncio.sleep", new=AsyncMock()):
                    asyncio.run(h.guard({}))
                self.assertFalse(h.ready)
                self.assertIsNone(h.contact)
                self.assertNotIn(b"DISCONNECT", h.control.output)
                report = self.st.report()
                self.assertTrue(report["live"]["keyed"])
                self.assertIn("stopping transmission", report["live"]["state"])
                self.assertEqual(report["history"][0]["result"], "No connection")
                self.assertFalse(report["history"][0]["stats"]["connected"])
                self.assertIsNone(report["history"][0]["stats"]["duration_s"])

    def test_connected_session_survives_call_deadline(self):
        h = self.host(answer=True)
        h.on_control("CONNECTED K2ABC W1XYZ 500")
        h.keyboard.active = True
        h.started -= 65
        self.assertFalse(h.expire_call())
        self.assertTrue(h.ready)
        self.assertTrue(h.contact)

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

    def test_detector_upgrade_and_modem_capabilities(self):
        old = {k: v for k, v in self.c.items() if k not in detector.DEFAULTS and k != "rx_filter_hz"}
        original = json.dumps(old)
        self.st.config.write_text(original)
        self.assertEqual(detector.settings(self.st.read()), detector.DEFAULTS)
        self.assertEqual(self.st.config.read_text(), original)
        binary = self.st.home / "mercury"
        binary.write_bytes(b"channel:busy_threshold_db\x00channel:busy_hang_ms_suffix\x00")
        self.assertEqual(gateway.detector_keys(binary), ["busy_threshold_db"])
        with patch.object(gateway, "detector_keys", return_value=["busy_threshold_db"]):
            c = self.st.save(dict(old, busy_threshold_db=14, rx_filter_hz=2800), False, False)
            self.assertIn("busy_threshold_db = 14", ini(c))
            with self.assertRaisesRegex(ValueError, "installed Mercury"):
                self.st.save(dict(c, busy_hang_ms=2000), False, False)
            saved = self.st.save(dict(old, revision=c["revision"]), False, False)
        self.assertEqual((saved["busy_threshold_db"], saved["rx_filter_hz"]), (14, 2800))
        self.assertEqual(discovery.report(self.st, True)["station"]["detector"]["busy_threshold_db"], 14)

    def test_detector_only_save_preserves_rest_and_checks_revision(self):
        old = self.st.save(dict(self.c, answer=True, posts=True), False, True)
        controls = dict(detector.settings(old), rx_filter_hz=0, revision=old["revision"], busy_threshold_db=14)
        with patch.object(gateway, "detector_keys", return_value=list(detector.DEFAULTS)):
            saved = self.st.save(controls, False, True, detector_only=True)
            self.assertEqual(saved, dict(old,revision=old["revision"]+1,busy_threshold_db=14))
            with self.assertRaisesRegex(ValueError,"another window"):
                self.st.save(controls,False,True,detector_only=True)
            for request in ({"revision":saved["revision"]},dict(controls,frequency=12345)):
                with self.assertRaisesRegex(ValueError,"receiver settings"):
                    self.st.save(request,False,True,detector_only=True)

    def test_live_spectrum_tracks_quiet_noise_and_tone_without_events(self):
        def wire(levels):
            return struct.pack("<4sHH512f", b"YRCM",512,8000,*levels)
        m = spectrum.SpectrumMeter()
        now = time.monotonic()
        floor = [-60.0]*512
        m.update(wire(floor),None,now,120)
        self.assertEqual(m.snapshot()["excess_db"],0)
        tone = floor.copy()
        tone[190:210] = [-42.0]*20
        m.update(wire(tone),None,now+.05,121)
        self.assertGreater(m.snapshot()["excess_db"],15)
        self.assertAlmostEqual(m.snapshot()["peak_hz"],1550,delta=100)
        self.assertEqual(m.snapshot()["floor_db"],-60)
        self.assertFalse(m.snapshot()["anchored"])
        # A sudden broadband change before any native transition must not leave
        # the meter comparing a full receiver signal to a stale start-up floor.
        m.update(wire([-35.0]*512),None,now+.08,121)
        self.assertEqual(m.snapshot()["excess_db"],0)
        m.anchor(-38)
        m.update(wire([-35.0]*512),True,now+.10,121)
        self.assertTrue(m.snapshot()["anchored"])
        self.assertAlmostEqual(m.snapshot()["excess_db"],3,delta=.1)
        with patch("mercury_gateway_spectrum.time.monotonic", return_value=now+5):
            self.assertIn("reason",m.snapshot())
        m.update(wire([-230.0]*512),False,now+.1,122)
        self.assertIn("silence",m.snapshot()["reason"])
        for invalid in (b"",wire(floor)[:-4],wire([float("nan")]*512)):
            self.assertEqual(spectrum.passband(invalid),[])
        m.reset("New dial")
        self.assertIsNone(m.floor)
        self.assertNotIn("excess_db",m.snapshot())

    def test_detector_limits_and_transmission_interlocks(self):
        with patch.object(gateway, "detector_keys", return_value=list(detector.DEFAULTS)):
            for key, (_, low, high) in detector.LIMITS.items():
                for value in (low, high):
                    gateway.validate(dict(self.c, **{key:value}), True, True)
                for value in (low-1, high+1, True, 3.5):
                    with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                        gateway.validate(dict(self.c, **{key:value}), True, True)
            c = dict(self.c, busy_detect=False)
            gateway.validate(c, True, True)
            self.assertIn("busy_detect = false", ini(c))
            for change in (dict(answer=True), dict(probes=True), dict(beacon=True,answer=True),
                           dict(scan=True,calling=[10140000])):
                with self.assertRaisesRegex(ValueError, "detection is required"):
                    gateway.validate(dict(c, **change), True, True)
            for width in (-1, 100000, False):
                with self.assertRaises(ValueError):
                    gateway.validate(dict(c, rx_filter_hz=width), True, True)

    def test_only_receiver_edits_preserve_an_existing_probe_permit(self):
        base = detector.operating_settings(self.c)
        changed = dict(self.c, revision=2, busy_threshold_db=12, rx_filter_hz=2400)
        self.assertEqual(base, detector.operating_settings(changed))
        for change in (dict(probes=True), dict(announcements="automatic"), dict(frequency=10137000),
                       dict(busy_detect=False), dict(callsign="K2ABC"), dict(start="16:40")):
            self.assertNotEqual(base, detector.operating_settings(dict(changed,**change)))

    def test_detector_reports_only_native_measurements(self):
        h = self.host()
        line = (b"[modem-rx] channel BUSY (floor=-53.1 dB; peak -38.3 dB at 1512 Hz, +14.8 dB over the floor; "
                b"quietest -54.0 dB at 420 Hz; 2/16 bands over the threshold)\n")
        async def report():
            rd = asyncio.StreamReader()
            rd.feed_data(line + line.replace(b"BUSY", b"CLEAR") + b"channel BUSY (floor=unknown)\n")
            rd.feed_eof()
            await h.diagnostics(rd)
        asyncio.run(report())
        h.publish(True)
        row = self.st.report()["live"]
        self.assertIsNone(row["busy"])  # The TNC supplies the current verdict.
        edge = row["detector_edge"]
        self.assertEqual(edge["verdict"], "CLEAR")
        self.assertEqual((edge["floor_db"],edge["excess_db"],edge["peak_hz"],edge["quiet_hz"],edge["bands_over"]),
                         (-53.1,14.8,1512,420,2))
        self.assertEqual(len(self.st.report()["diagnostics"]), 1)
        self.assertEqual(self.st.report()["diagnostics"][0]["detail"]["busy_threshold_db"], 10)
        self.assertIsNone(detector.transition(line.replace(b"2/16", b"64/16")))

    def test_receive_audio_levels_and_guards(self):
        silence = detector.audio_levels(bytes(32000))
        self.assertIsNone(silence["rms_dbfs"])
        self.assertIsNone(silence["strongest_band_hz"])
        signal = array.array("h", (round(12000*math.sin(2*math.pi*1250*n/8000)) for n in range(16000)))
        signal[0] = -32768
        if sys.byteorder != "little":
            signal.byteswap()
        levels = detector.audio_levels(signal.tobytes())
        self.assertEqual(levels["clipped"], 1)
        self.assertEqual(levels["strongest_band_hz"], 1275)
        self.assertAlmostEqual(levels["rms_dbfs"], -11.7, delta=.2)
        with patch.dict("os.environ", GW_OWNER="another"), self.assertRaisesRegex(ValueError, "Assign"):
            detector.sample_audio(self.st)
        live = dict(updated=time.time(), visit="one", dial=10135000, keyed=False, state="Listening")
        for updates in (dict(keyed=True),dict(pending=True),dict(peer="K2ABC"),dict(updated=time.time()-12)):
            self.st.live.write_text(json.dumps(dict(live,**updates)))
            with self.assertRaisesRegex(ValueError,"Wait for a listening"):
                detector.listening(self.st)

    def test_request_radio_filter_without_rewriting_frequency(self):
        c = dict(self.c, rx_filter_hz=3000, answer=True)
        old, wanted = (c["frequency"], "USB", 1700), (c["frequency"], "USB", 3000)
        with patch("mercury_gateway_host.read_dial", side_effect=[old,wanted]), \
                patch("mercury_gateway_host.rig", return_value=["0"]) as cat:
            tune(c)
        writes = [args for args, _ in cat.call_args_list if args[0] in ("F", "M", "T")]
        self.assertEqual(writes, [("M","USB","3000")])
        with patch("mercury_gateway_host.read_dial", return_value=old):
            with self.assertRaisesRegex(DialMismatch, "3000 Hz, radio reports 1700 Hz"):
                require_dial(c)
            self.assertEqual(require_dial(self.c), 1700)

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

    def test_dial_readback_reports_the_actual_difference(self):
        profile = dict(self.c, frequency=10135, mode="PKTUSB")
        with patch("mercury_gateway_host.read_dial", return_value=(10135000, "PKTUSB", 2400)):
            with self.assertRaises(DialMismatch) as error:
                require_dial(profile)
            self.assertIn("10,135 Hz, radio reports 10,135,000 Hz", str(error.exception))
            self.assertNotIn("Mode requested", str(error.exception))
        with patch("mercury_gateway_host.read_dial", return_value=(10135, "USB", 2400)):
            with self.assertRaisesRegex(DialMismatch, "Mode requested PKTUSB, radio reports USB"):
                require_dial(profile)

    def test_slow_cat_readback_does_not_repeat_the_write(self):
        old = (self.c["frequency"] - 1000, "USB", 2400)
        with patch("mercury_gateway_host.read_dial", side_effect=[old, old, (self.c["frequency"], "USB", 2400)]), \
                patch("mercury_gateway_host.rig", side_effect=lambda op, *args, **kw: ["0"] if op in ("t", "s") else ["RPRT 0"]) as cat:
            tune(dict(self.c, answer=True))
        writes = [args for args, _ in cat.call_args_list if args[0] in ("M", "F", "T")]
        self.assertEqual(writes, [("F", str(self.c["frequency"]))])

    def test_failed_tune_stops_with_readback_and_split_never_writes(self):
        c = dict(self.c, answer=True)
        with patch("mercury_gateway_host.read_dial", return_value=(c["frequency"] + 1000, "PKTUSB", 2400)), \
                patch("mercury_gateway_host.rig", return_value=["0"]) as cat, \
                patch("mercury_gateway_host.time.monotonic", side_effect=[0, 3]):
            with self.assertRaisesRegex(DialMismatch, "radio reports 10,136,000 Hz.*radio reports PKTUSB"):
                tune(c)
            self.assertEqual([args[0] for args, _ in cat.call_args_list], ["t", "s", "M", "F"])
        with patch("mercury_gateway_host.rig", side_effect=[["0"], ["1", "VFOB"]]) as cat, \
                self.assertRaisesRegex(ValueError, "simplex"):
            tune(c)
        self.assertEqual([args[0] for args, _ in cat.call_args_list], ["t", "s"])

    def test_supervisor_observes_after_a_rejected_tune_until_readback_matches(self):
        self.st.save(self.c, False, False)
        (self.st.runtime / "cat").touch()
        proxy = Mock(returncode=None, wait=AsyncMock())
        with patch("mercury_gateway_host.asyncio.create_subprocess_exec", AsyncMock(return_value=proxy)), \
                patch("mercury_gateway_host.subprocess.run", return_value=Mock(stdout="", stderr="")), \
                patch("mercury_gateway_host.check_audio"), patch("mercury_gateway_host.asyncio.sleep", AsyncMock()), \
                patch("mercury_gateway_host.tune", side_effect=DialMismatch("wrong dial")) as write, \
                patch("mercury_gateway_host.require_dial", side_effect=[DialMismatch("still wrong"), None]) as read, \
                patch.object(Host, "run", AsyncMock(side_effect=RuntimeError("modem started"))), \
                self.assertRaisesRegex(RuntimeError, "modem started"):
            asyncio.run(supervise(self.st))
        write.assert_called_once()
        self.assertEqual(read.call_count, 2)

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

    def test_local_board_uses_saved_callsign_and_does_not_require_caller_posting(self):
        with self.assertRaisesRegex(ValueError, "callsign"):
            self.st.operator_post({"body":"Open station"})
        self.st.save(self.c, False, False)
        post = self.st.operator_post({"body":"Open station"})
        self.assertEqual(post["call"],self.c["callsign"])
        h = self.host(answer=True)
        h.on_control("CONNECTED K2ABC W1XYZ 500")
        h.command("READ " + str(post["id"]))
        self.assertIn(b"W1XYZ: Open station", h.data.output)
        for invalid in ("   ", "x"*196, "first\nsecond", None):
            with self.assertRaises(ValueError):
                self.st.operator_post({"body":invalid})
        self.assertEqual(len(self.st.report()["posts"]),1)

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

    def test_modem_version_report_strips_terminal_colors(self):
        from mercury_gateway_host import version_line
        self.assertEqual(version_line("\x1b[0;31mRhizomatica Mercury Version 1.9.27 (git 2433fa0d)\x1b[0m\n"),
                         "Rhizomatica Mercury Version 1.9.27 (git 2433fa0d)")
        self.assertIsNone(version_line("Not installed"))

    def test_discovery_wire_and_legacy_snr_pairing(self):
        c = dict(self.c, callsign="AB1", frequency=14105000, grid="AA00", bandwidth=500)
        wire = bytes.fromhex("e2 51 af 00 00 00 00 a8 39 d7 00 01 00 01")
        self.assertEqual(discovery.station_frame(c), wire)
        values = discovery.decode_frame(wire)
        self.assertEqual(values, ("AB1", 14105000, "AA00", 500))
        self.assertEqual(discovery.decode_frame(wire[:7] + bytes(7)), ("AB1", None, None, None))
        self.assertIsNone(discovery.decode_frame(bytes(14)))
        h = self.host()
        for monitor_first in (False, True):
            if monitor_first:
                h.on_control("MONITOR DATAC16 STATION LAYOUT=2 SNR=-5.5")
            h.announcement(values, None, "KISS")
            if not monitor_first:
                h.on_control("MONITOR DATAC16 STATION LAYOUT=2 SNR=-5.5")
        h.on_control("MONITOR MFSK STATION LAYOUT=2 CALL=AB2 FREQ=14100000 BW=500 SNR=-1")
        h.on_control("MONITOR DATAC16 STATION LAYOUT=1 CALL=AB3 FREQ=14100000 BW=500 SNR=-1")
        rows = discovery.report(self.st, True)["announcements"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["snr_db"] == -5.5 and r["source"] == "KISS+MONITOR" for r in rows))
        self.assertTrue(all(r["utc"].endswith("Z") and r["received_hz"] != r["advertised_hz"] for r in rows))

    def test_discovery_profile_upgrade_bounds_and_offsets(self):
        old = {k: v for k, v in self.c.items() if k not in discovery.DISCOVERY}
        self.st.config.write_text(json.dumps(old))
        self.assertFalse(self.st.read()["scan"])
        c = dict(self.c, scan=True, calling=[10140000, 10141000], visit_interval=90, dwell=15, jitter=10)
        saved = self.st.save(c, False, False)
        for change in (dict(calling=[0]), dict(calling=[True]), dict(calling=[c["frequency"]]), dict(calling=[]),
                       dict(jitter=90), dict(dwell=14), dict(announcements="automatic"), dict(beacon=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                gateway.validate(dict(c, **change), False, False)
        with patch("mercury_gateway_discovery.time.monotonic", return_value=100), patch("mercury_gateway_discovery.random.randint", return_value=-7):
            plan = discovery.Visits(saved)
            self.assertEqual(plan.deadline, 183)
            plan.deadline = 99
            self.assertEqual(plan.target(), 10140000)
            plan.arrived(10140000)
            self.assertEqual(plan.deadline, 115)
            plan.deadline = 99
            self.assertEqual(plan.target(), c["frequency"])

    def test_busy_pending_tx_and_ack_race_hold_the_radio(self):
        async def trial():
            h = self.host(scan=True, calling=[10140000], answer=True)
            h.visits.deadline = 0
            h.on_control("BUFFER 0")
            for event in ("BUSY ON", "PENDING", "PTT ON"):
                h.on_control(event)
                h.activity = 0
                with patch("mercury_gateway_host.rig", side_effect=AssertionError("unsafe CAT access")):
                    await h.visit_tick()
                self.assertIsNone(h.target)
                h.on_control({"BUSY ON": "BUSY OFF", "PENDING": "CANCELPENDING", "PTT ON": "PTT OFF"}[event])
            h.activity = 0

            async def reply(cmd):
                if cmd == "LISTEN OFF":
                    h.on_control("PENDING")
                return True
            h.tnc_ack = reply
            with patch("mercury_gateway_host.dial_ok", return_value=True), patch("mercury_gateway_host.rig", return_value=["0"]):
                await h.visit_tick()
            self.assertTrue(h.hold)
            self.assertIsNone(h.target)
            self.assertIn("Channel busy", [r["detail"]["reason"] for r in self.st.report()["diagnostics"]])
        asyncio.run(trial())

    def test_observed_missed_calls_correlate_but_decoder_holds_do_not(self):
        h = self.host(answer=True)
        h.on_control("MONITOR DATAC16 STATION LAYOUT=2 CALL=K2ABC FREQ=7102500 GRID=CM87 BW=2300 SNR=-4.5")
        for addressed in (False, True):
            h.on_control("PENDING")
            if addressed:
                async def log():
                    rd = asyncio.StreamReader()
                    rd.feed_data(b"Incoming connection from K2ABC on W1XYZ (pending)\n")
                    rd.feed_eof()
                    await h.diagnostics(rd)
                asyncio.run(log())
            h.on_control("CANCELPENDING")
        rows = [e for e in discovery.report(self.st, True)["diagnostics"] if e["kind"] == "missed_call"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["detail"]["announcement"]["advertised_hz"], 7102500)
        h.on_control("PENDING")
        h.on_control("CONNECTED K2ABC W1XYZ 500")
        h.on_data(b"INFO\r")
        h.on_control("DISCONNECTED")
        stats = discovery.report(self.st, True)["contacts"][0]["stats"]
        self.assertEqual(stats["announcement"]["id"], rows[0]["detail"]["announcement"]["id"])
        self.assertGreaterEqual(stats["setup_s"], 0)
        self.assertGreater(stats["host_bps"], 0)
        self.assertNotIn("posts", discovery.report(self.st, True))

    def test_hop_checks_physical_radio_and_waits_for_readback_without_resending(self):
        from mercury_gateway_host import confirm_hop, hop
        c = self.st.save(dict(self.c, scan=True, calling=[10140000]), False, False)
        plan = discovery.Visits(c)
        with patch("mercury_gateway_host.dial_ok", return_value=True), patch("mercury_gateway_host.rig", return_value=["1"]) as cat:
            with self.assertRaisesRegex(ValueError, "Retune deferred"):
                hop(self.st, plan, 10140000, None)
            self.assertEqual([i.args for i in cat.call_args_list], [("t",)])
        with patch("mercury_gateway_host.dial_ok", side_effect=[True, False, True]), patch("mercury_gateway_host.rig", return_value=["0"]) as cat:
            hop(self.st, plan, 10140000, None)
            self.assertEqual([i.args for i in cat.call_args_list if i.args[0] == "F"], [("F", "10140000")])
        self.assertTrue(plan.away)
        self.assertEqual(self.st.report()["diagnostics"][0]["kind"], "retune")
        plan.confirming = (c["frequency"], None, 0)
        with patch("mercury_gateway_host.dial_ok", return_value=False), patch("mercury_gateway_host.rig") as cat:
            with self.assertRaisesRegex(ValueError, "readback"):
                confirm_hop(self.st, plan)
            cat.assert_not_called()
        self.assertTrue(plan.away)
        with patch("mercury_gateway_host.dial_ok", return_value=True), patch("mercury_gateway_host.rig", return_value=["0"]):
            confirm_hop(self.st, plan)
        self.assertFalse(plan.away)

    def test_probe_failure_is_attributed_without_fabricated_throughput(self):
        c = self.st.save(dict(self.c, probes=True), False, True)
        plan = discovery.Visits(c)
        observation = dict(id=10, call="K2ABC", advertised_hz=10141000, bandwidth=500)
        plan.arrived(10141000, observation)
        h = Host(self.st, c, plan)
        h.ready = True
        h.control = Writer()
        h.on_control("BUFFER 0")
        h.activity = 0
        with patch("mercury_gateway_host.dial_ok", return_value=True), patch("mercury_gateway_host.rig", return_value=["0"]):
            asyncio.run(h.probe_tick())
        self.assertIn(b"CONNECT W1XYZ K2ABC\r", h.control.output)
        h.on_control("WRONG")
        row = discovery.report(self.st, True)["contacts"][0]
        self.assertEqual(row["result"], "Modem refused connect")
        self.assertFalse(row["stats"]["connected"])
        self.assertEqual(row["stats"]["announcement"]["id"], 10)
        self.assertIsNone(row["stats"]["host_bps"])
        self.assertGreaterEqual(row["stats"]["attempt_s"], 0)

    def test_scheduled_announcement_defaults_and_single_submission(self):
        async def trial():
            c = self.st.save(dict(self.c, scan=True, calling=[10140000], announcements="automatic"), False, True)
            plan = discovery.Visits(c)
            plan.arrived(10140000)
            h = Host(self.st, c, plan)
            h.ready = True
            h.broadcast = Writer()
            h.on_control("BUFFER 0")
            h.activity = 0
            await h.visit_tick()
            self.assertFalse(h.broadcast.output)  # no modem capability acknowledgment
            h.wire_ready = True
            h.on_control("BUSY ON")
            h.activity = 0
            await h.visit_tick()
            self.assertFalse(h.broadcast.output)
            h.on_control("BUSY OFF")
            h.activity = 0
            with patch("mercury_gateway_host.rig", return_value=["0"]), patch("mercury_gateway_host.dial_ok", return_value=True):
                await h.visit_tick()
                await h.visit_tick()
            self.assertEqual(h.broadcast.output, discovery.kiss_frame(discovery.station_frame(c)))
            self.assertTrue(Host(self.st, c, plan).attempted)
            h.on_control("PENDING")
            self.assertFalse((self.st.runtime / "permit").exists())
        asyncio.run(trial())

    def test_partial_kiss_stream_and_nonstation_frames(self):
        async def receive():
            rd = asyncio.StreamReader()
            wire = discovery.station_frame(dict(self.c, frequency=0x00dbc000))
            rd.feed_data(b"\xc0\x00wrong\xc0\x03\xdb\x01\xc0")
            for b in discovery.kiss_frame(wire):
                rd.feed_data(bytes([b]))
            rd.feed_eof()
            result = await anext(discovery.station_messages(rd))
            self.assertEqual(result[1], 0x00dbc000)
        asyncio.run(receive())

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


class FileOfferPolicy(unittest.TestCase):
    def test_unapproved_offers_emit_nothing(self):
        from types import SimpleNamespace
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock
        from mercury_gateway_files import Direct
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            host = SimpleNamespace(station=SimpleNamespace(home=home), data=Mock(), stats={"tx_bytes":0}, peer="K1ABC")
            direct = Direct(host)
            offer = "DXBF1 OFFER " + "a"*64 + " 1 sample.txt"
            self.assertTrue(direct.line(offer))
            host.data.write.assert_not_called()
            (home/"accept-files").touch()
            for _ in range(6):
                direct.rx = None
                direct.line(offer)
            self.assertEqual(host.data.write.call_count, 4)


if __name__ == "__main__":
    unittest.main()
