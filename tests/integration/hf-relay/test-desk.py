#!/usr/bin/env python3
"""Receive isolation, KISS framing and station identity constraints on the production client."""
import unittest
from hfrelay import AirGate


def ax(call, last):
    call, _, ssid = call.partition("-")
    return bytes(ord(c) << 1 for c in call.ljust(6)) + bytes([0x60 | (int(ssid or 0) << 1) | int(last)])


def frame(origin="N0LAB-1", target="HMNET", body=b"test"):
    raw = ax(target, False) + ax(origin, True) + b"\x03\xf0" + body
    return b"\0" + raw.replace(b"\xdb",b"\xdb\xdd").replace(b"\xc0",b"\xdb\xdc")


class GateTest(unittest.TestCase):
    def test_monitor_rejects_every_outbound_frame(self):
        gate = AirGate("N0LAB-1",False)
        self.assertFalse(gate.permits(frame(),0))

    def test_only_station_ui_packets_are_allowed(self):
        gate = AirGate("N0LAB-1",True)
        self.assertTrue(gate.permits(frame(body=b"\xc0\xdb"),0))
        self.assertFalse(gate.permits(frame(origin="N0LAB-2"),0))
        self.assertFalse(gate.permits(frame(target="APRS"),0))
        self.assertFalse(gate.permits(b"\x03abc",0))
        self.assertFalse(gate.permits(frame(body=b"x"*400),0))

    def test_packet_budget_recovers_after_a_minute(self):
        gate = AirGate("N0LAB-1",True)
        packet = frame(body=b"x"*250)
        self.assertTrue(all(gate.permits(packet,0) for _ in range(3)))
        self.assertFalse(gate.permits(packet,45))
        self.assertTrue(gate.permits(packet,61))


if __name__=="__main__":
    unittest.main()
