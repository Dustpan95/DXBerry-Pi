"""Exercise the operator window and real kissutil against an isolated loopback modem."""
import os
import socketserver
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "provision/lib"))
import hfpacket_panel as panel


def address(call, last):
    return bytes(ord(c) << 1 for c in call.ljust(6)) + bytes([0x61 if last else 0x60])


class Modem(socketserver.BaseRequestHandler):
    def handle(self):
        for call, payload in [("N0AAA", ">Monitoring 30 meters"), ("N0BBB", "!3709.89N/10052.27W-Kansas"),
                              ("N0CCC", ":W0BTE    :Copy your last packet")]:
            frame = address("APRS", False) + address(call, True) + b"\x03\xf0" + payload.encode()
            try:
                self.request.sendall(b"\xc0\x00" + frame + b"\xc0")
            except OSError:
                return
        while data := self.request.recv(4096):
            with open(os.environ["HF_TEST_OUTPUT"], "ab") as output:
                output.write(data)


def wait_for(root, predicate):
    until = time.monotonic() + 10
    while time.monotonic() < until:
        root.update()
        if predicate():
            return
        time.sleep(.03)
    raise AssertionError("Timed out waiting for the packet window or test modem")


def test_window(tmp):
    fake = tmp / "direwolf"
    fake.write_text('#!/bin/sh\nexec python3 "$HF_TEST_SCRIPT" --modem\n')
    fake.chmod(0o755)
    os.environ["HF_TEST_SCRIPT"] = str(Path(__file__).resolve())
    os.environ["PATH"] = str(tmp) + ":" + os.environ["PATH"]
    output = tmp / "submitted"
    os.environ["HF_TEST_OUTPUT"] = str(output)
    config = tmp / "HF.conf"
    config.write_text("MYCALL W0BTE\nADEVICE null default\n")
    root = tk.Tk()
    view = panel.Panel(root, config)
    try:
        wait_for(root, lambda: view.ready and view.rx >= 3)
        assert view.rx == 3 and not output.exists()
        item = view.tree.get_children()[1]
        assert "100°52.27′ W" in view.tree.item(item, "values")[3]
        view.tree.selection_set(item)
        root.update()
        assert "N0BBB>APRS:!" in view.detail.get("1.0", "end")
        if len(sys.argv) == 3 and sys.argv[1] == "--screenshot":
            from PIL import ImageGrab
            x, y = root.winfo_rootx(), root.winfo_rooty()
            ImageGrab.grab((x, y, x + root.winfo_width(), y + root.winfo_height()),
                           xdisplay=os.environ["DISPLAY"]).save(sys.argv[2])
        view.compose.invoke()
        widgets = view.dialog.winfo_children()
        entry = next(w for w in widgets if type(w) is ttk.Entry)
        entry.insert(0, "N0BBB-2")
        next(w for w in widgets if isinstance(w, tk.Text)).insert("1.0", "Test reply")
        next(w for w in widgets if isinstance(w, tk.Button) and w["text"] == "Transmit packet").invoke()
        wait_for(root, lambda: output.exists() and b":N0BBB-2  :Test reply" in output.read_bytes())
        assert view.rx == 3 and view.tree.item(view.tree.get_children()[0], "values")[2] == "Queued"
    finally:
        view.close()
        view.proc.wait(timeout=5)
    config.write_text("MYCALL W0BTE\nADEVICE default null\n")
    root = tk.Tk()
    view = panel.Panel(root, config)
    try:
        wait_for(root, lambda: view.ready and view.rx == 3)
        assert str(view.compose["state"]) == "disabled"
        assert "Receive only" in view.state["text"]
    finally:
        view.close()
        view.proc.wait(timeout=5)


if __name__ == "__main__":
    if sys.argv[1:] == ["--modem"]:
        socketserver.ThreadingTCPServer.allow_reuse_address = True
        with socketserver.ThreadingTCPServer(("127.0.0.1", 8311), Modem) as server:
            server.serve_forever()
    else:
        with tempfile.TemporaryDirectory() as work:
            test_window(Path(work))
        print("HF packet window passed RX, send, receive-only and shutdown checks")
