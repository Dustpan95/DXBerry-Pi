"""Exercise each adapter against Pat's native settings format and separate persistent mailbox."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

LIB = Path(__file__).resolve().parents[2] / "provision/lib"
sys.path.insert(0, str(LIB))
from winlink_transport import prepare, profile


class TransportTest(unittest.TestCase):
    def test_all_modems(self):
        settings = {"mycall": "N0CALL", "secure_login_password": "bench", "native_field": 123, "listen": ["ardop"]}
        wire = {"ptt":"cat", "device":"plughw:CARD=BENCH,DEV=0", "rigctld":"127.0.0.1:4534"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root/"home"
            cfg = home/".config/pat/config.json"
            cfg.parent.mkdir(parents=True)
            cfg.write_text(json.dumps(settings))
            cases = [
                ({"mode":"packet300"}, "agwpe", "addr", "127.0.0.1:8312"),
                ({"mode":"packet1200"}, "ax25", "engine", "agwpe"),
                ({"mode":"agwpe", "endpoint":"tnc.local:8000", "channel": 2}, "agwpe", "radio_port", 2),
                ({"mode":"varafm", "endpoint":"vhf.local:8300"}, "varafm", "ptt_ctrl", False),
                ({"mode":"varahf", "endpoint":"[::1]:8300", "bandwidth":500}, "varahf", "bandwidth", 500),
                ({"mode":"pactor", "path":"/dev/serial/by-id/test", "baud":57600}, "pactor", "baudrate", 57600),
                ({"mode":"kenwood", "path":"/dev/serial/by-id/test", "baud":9600}, "serial-tnc", "type", "kenwood")
            ]
            for raw, section, field, expected in cases:
                request = json.dumps({"profile":raw, "wiring":wire})
                cmd = [sys.executable, str(LIB/"winlink_transport.py"), "prepare", "-", str(home), "radio1", str(root)]
                subprocess.run(cmd, input=request, text=True, check=True)
                mode = raw["mode"]
                self.assertEqual((root/"transport").read_text().strip(), mode)
                path = home/".config/dxberry-winlink/radio1"/(mode+".json")
                native = json.loads(path.read_text())
                self.assertEqual(native[section][field], expected)
                self.assertEqual(native["listen"], [])
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                native["custom"] = 42
                path.write_text(json.dumps(native))
                subprocess.run(cmd, input=request, text=True, check=True)
                self.assertEqual(json.loads(path.read_text())["custom"], 42)
                if mode.startswith("packet"):
                    conf = (root/"direwolf.conf").read_text()
                    self.assertIn("MODEM "+mode[6:], conf)
                    self.assertIn("PTT RIG 2 127.0.0.1:4534", conf)
                    self.assertNotIn("BEACON", conf)
            self.assertEqual(json.loads(cfg.read_text()), settings)
            with self.assertRaises(ValueError):
                prepare(profile({"mode":"packet300"}), settings, home, root, dict(wire,ptt="none"))

    def test_invalid_endpoints_and_devices(self):
        for p in [{"mode":"agwpe","endpoint":v} for v in ("not-an-address", "machine:0", "0.0.0.0:10", "224.0.0.1:23", "x\n:23")] + [
            {"mode":"pactor","baud":9600,"path":"/dev/ttyUSB0"}, {"mode":"kenwood","baud":True,"path":"/dev/serial/by-id/.."},
            {"mode":"varahf","endpoint":"a.local:8300","bandwidth":900}]:
            with self.subTest(p=p), self.assertRaises(ValueError):
                profile(p)


if __name__ == "__main__":
    unittest.main()
