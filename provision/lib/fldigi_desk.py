"""Touch controls for a single, locally owned fldigi; leave RF keying to its native GUI."""
import json
import sys
import time
from xmlrpc.client import Fault, ProtocolError, ServerProxy, Transport

MODES = ("RTTY", "WEFAX576", "WEFAX288", "MFSK16", "MFSK32", "MFSK64", "MFSK128", "NAVTEX", "SITORB")


class LocalTransport(Transport):
    def make_connection(self, host):
        connection = super().make_connection(host)
        connection.timeout = 10
        return connection


# Each control uses fldigi's own live readback in the same units as its setter.
RTTY = {
    "carrier": ("modem.get_carrier", "modem.set_carrier", 100, 3500),
    "afc": ("main.get_afc", "main.set_afc", None, None),
    "reverse": ("main.get_reverse", "main.set_reverse", None, None),
    "squelch": ("main.get_squelch", "main.set_squelch", None, None),
    "level": ("main.get_squelch_level", "main.set_squelch_level", 0, 100),
}


def rtty_controls(rpc):
    values = {key: getattr(rpc, getter)() for key, (getter, _, _, _) in RTTY.items()}
    return dict(values=values, quality=rpc.modem.get_quality(), bandwidth=rpc.modem.get_bandwidth(),
                sideband=rpc.main.get_wf_sideband(), status=rpc.main.get_status1())


def adjust(rpc, data):
    if not isinstance(data, dict) or set(data) != {"key", "value", "previous"} or not isinstance(data["key"], str) or data["key"] not in RTTY:
        raise ValueError("Choose an RTTY receiver control.")
    key, value = data["key"], data["value"]
    getter, setter, low, high = RTTY[key]
    if low is None:
        if not isinstance(value, bool):
            raise ValueError("Choose on or off.")
    elif type(value) is not int or not low <= value <= high:
        raise ValueError(f"Choose a whole number from {low} through {high}.")
    if rpc.main.get_trx_state() != "RX" or rpc.modem.get_name() != "RTTY":
        raise ValueError("Select RTTY and return to receive first.")
    if getattr(rpc, getter)() != data["previous"]:
        raise ValueError("This setting changed in fldigi. Read the current value before retrying.")
    getattr(rpc, setter)(float(value) if key == "level" else value)
    for _ in range(8):
        if getattr(rpc, getter)() == value:
            return snapshot(rpc)
        time.sleep(.05)
    raise ValueError("fldigi did not confirm this adjustment.")


def snapshot(rpc):
    active = rpc.modem.get_name()
    supported = set(rpc.modem.get_names())
    length = rpc.text.get_rx_length()
    size = min(length, 2048)
    received = rpc.text.get_rx(length - size, size) if size else b""
    return {
        "rtty": rtty_controls(rpc) if active == "RTTY" else None,
        "mode": active, "choices": [mode for mode in MODES if mode in supported],
        "state": rpc.main.get_trx_state(), "version": rpc.fldigi.version(),
        "carrier_hz": rpc.modem.get_carrier(), "dial_hz": rpc.rig.get_frequency(),
        "text": received.decode("utf-8", errors="replace"),
        "fax": rpc.wefax.state_string() if active.startswith("WEFAX") else None,
    }


def change(rpc, request):
    if not isinstance(request, dict) or set(request) != {"mode", "current"}:
        raise ValueError("Choose a mode and refresh the current session.")
    mode = request["mode"]
    if mode not in MODES or mode not in rpc.modem.get_names():
        raise ValueError("This fldigi session does not offer the selected mode.")
    if rpc.modem.get_name() != request["current"] or rpc.main.get_trx_state() != "RX":
        raise ValueError("The operating mode changed or the radio is not receiving. Refresh before retrying.")
    if mode.startswith("WEFAX") or mode in ("NAVTEX", "SITORB"):
        rpc.main.rx_only()
    rpc.modem.set_by_name(mode)
    if rpc.modem.get_name() != mode:
        raise ValueError("fldigi did not confirm the requested mode.")
    return snapshot(rpc)


def main():
    action, port = sys.argv[1:]
    try:
        with ServerProxy(f"http://127.0.0.1:{int(port)}/RPC2", use_builtin_types=True,
                         transport=LocalTransport(use_builtin_types=True)) as rpc:
            if action == "status":
                result = snapshot(rpc)
            elif action == "adjust":
                result = adjust(rpc, json.loads(sys.stdin.buffer.read(1025)))
            elif action == "mode":
                result = change(rpc, json.loads(sys.stdin.buffer.read(1025)))
            else:
                raise ValueError("Unknown fldigi operation.")
            print(json.dumps(result))
    except (ValueError, OSError, Fault, ProtocolError) as err:
        print(f"fldigi: {err}", file=sys.stderr)
        sys.exit(4)


if __name__ == "__main__":
    main()
