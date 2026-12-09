"""Touch controls for a single, locally owned fldigi; leave RF keying to its native GUI."""
import json
import sys
from xmlrpc.client import Fault, ProtocolError, ServerProxy, Transport

MODES = ("RTTY", "WEFAX576", "WEFAX288", "MFSK16", "MFSK32", "MFSK64", "MFSK128")


class LocalTransport(Transport):
    def make_connection(self, host):
        connection = super().make_connection(host)
        connection.timeout = 10
        return connection


def snapshot(rpc):
    active = rpc.modem.get_name()
    supported = set(rpc.modem.get_names())
    length = rpc.text.get_rx_length()
    size = min(length, 2048)
    received = rpc.text.get_rx(length - size, size) if size else b""
    return {
        "mode": active, "choices": [mode for mode in MODES if mode in supported],
        "state": rpc.main.get_trx_state(), "version": rpc.fldigi.version(),
        "carrier_hz": rpc.modem.get_carrier(),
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
    if mode.startswith("WEFAX"):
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
