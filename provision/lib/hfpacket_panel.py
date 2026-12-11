"""HF APRS program window. The existing modem helper owns the radio and KISS port."""
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from tkinter import ttk

PAPER = "#f3f2ed"
INK = "#172b31"
TEAL = "#00665c"
MUTED = "#4f6669"
WHITE = "#ffffff"
CALL = r"[A-Z0-9]{1,6}(?:-(?:[0-9]|1[0-5]))?"
HEADER = re.compile(rf"{CALL}>{CALL}(?:,{CALL}\*?){{0,8}}")
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
BACKEND = Path(__file__).resolve().parents[1] / "bin" / "dxberry-hfpacket-terminal"


def profile(path):
    call, output = "", "null"
    for line in path.read_text().splitlines():
        fields = line.split("#", 1)[0].split()
        if len(fields) == 2 and fields[0] == "MYCALL":
            call = fields[1].upper()
        if len(fields) >= 2 and fields[0] == "ADEVICE":
            output = fields[-1]
    return call, bool(re.fullmatch(CALL, call) and call != "NOCALL" and output != "null")


def make_frame(kind, call, target, body):
    if not body.strip() or not body.isascii() or not body.isprintable():
        raise ValueError("Enter a single line of printable ASCII text.")
    if kind == "Raw frame":
        header, sep, payload = body.partition(":")
        if not sep or not HEADER.fullmatch(header.upper()) or not 1 <= len(payload) <= 256:
            raise ValueError("Use CALL>DEST[,PATH]:text with up to 256 payload characters.")
        return header.upper() + ":" + payload
    if kind == "Message":
        target = target.strip().upper()
        if not re.fullmatch(CALL, target):
            raise ValueError("Enter a destination callsign, optionally with an SSID.")
        if len(body) > 67:
            raise ValueError("An APRS message can contain up to 67 characters.")
        return f"{call}>APRS::{target:<9}:{body}"
    if len(body) > 255:
        raise ValueError("A status report can contain up to 255 characters.")
    return f"{call}>APRS:>{body}"


def unpack(frame):
    head, _, body = frame.partition(":")
    source, _, dest = head.partition(">")
    if body.startswith(":") and len(body) >= 11 and body[10] == ":":
        return source, "Message", f"{body[1:10].strip()}  ·  {body[11:]}"
    if body.startswith(">"):
        return source, "Status", body[1:]
    if body[:1] in ("!", "=", "/", "@"):
        offset = 8 if body[0] in "/@" else 1
        match = re.match(r"(\d{2})([0-5]\d\.\d{2})([NS]).(\d{3})([0-5]\d\.\d{2})([EW]).(.*)", body[offset:])
        if match:
            lat, lm, ns, lon, om, ew, comment = match.groups()
            position = f"{lat}°{lm}′ {ns}   {lon}°{om}′ {ew}"
            return source, "Position", position + (f"  ·  {comment}" if comment else "")
    if body[:1] in ("!", "=", "@", "/", "`", "'"):
        return source, "Position", body
    return source, "Packet", body or dest


class Panel:
    def __init__(self, root, config):
        self.root = root
        self.call, self.tx_capable = profile(config)
        self.events = queue.Queue(maxsize=256)
        self.diagnostics = deque(maxlen=80)
        self.frames = {}
        self.rx = 0
        self.ready = False
        self.proc = None
        self.dialog = None
        self.timer = None
        root.title(f"HF APRS / Packet · {config.stem}")
        root.geometry("970x620")
        root.minsize(360, 340)
        root.configure(bg=PAPER)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Treeview", background=WHITE, fieldbackground=WHITE, foreground=INK,
                        font=("DejaVu Sans", 11), rowheight=34, borderwidth=0)
        style.configure("Treeview.Heading", background="#e0e7e3", foreground=INK,
                        font=("DejaVu Sans", 10, "bold"), relief="flat", padding=5)
        style.map("Treeview", background=[("selected", "#d6eae2")],
                  foreground=[("selected", INK)])
        top = tk.Frame(root, bg=INK, padx=18, pady=10)
        top.grid(row=0, column=0, sticky="ew")
        self.label(top, "HF APRS / Packet", 18, INK, WHITE, True).pack(side="left")
        self.label(top, f"{self.call}   /   {config.stem}", 11, INK, "#b3dbd3").pack(side="right")
        bar = tk.Frame(root, bg=PAPER, padx=16, pady=8)
        bar.grid(row=1, column=0, sticky="ew")
        self.label(bar, "Packet activity", 15, PAPER, INK, True).pack(side="left")
        self.count = self.label(bar, "0 received", 10, PAPER, MUTED)
        self.count.pack(side="left", padx=12)
        self.compose = self.button(bar, "Compose…", self.open_composer)
        self.compose.pack(side="right")
        self.compose.config(state="disabled")
        if not self.tx_capable:
            self.compose.config(text="Receive only")
        listing = tk.Frame(root, bg=WHITE)
        listing.grid(row=2, column=0, sticky="nsew", padx=16)
        listing.columnconfigure(0, weight=1)
        listing.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(listing, columns=("time", "station", "kind", "text"),
                                 show="headings", selectmode="browse", height=5)
        for key, name, width in (("time", "UTC", 85), ("station", "Station", 120),
                                 ("kind", "Type", 100), ("text", "Content", 360)):
            self.tree.heading(key, text=name, anchor="w")
            self.tree.column(key, width=width, minwidth=48, anchor="w", stretch=key == "text")
        self.tree.grid(row=0, column=0, sticky="nsew")
        across = ttk.Scrollbar(listing, orient="horizontal", command=self.tree.xview)
        across.grid(row=1, column=0, sticky="ew")
        self.tree.configure(xscrollcommand=across.set)
        scroll = ttk.Scrollbar(listing, command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.config(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", self.selected)
        self.empty = self.label(listing, "Waiting for the first HF packet", 13, WHITE, MUTED)
        self.empty.place(relx=.5, rely=.5, anchor="center")
        self.detail = tk.Text(root, height=2, wrap="char", background=PAPER, foreground=INK,
                              font=("DejaVu Sans Mono", 10), relief="flat", state="disabled")
        self.detail.grid(row=3, column=0, sticky="ew", padx=16, pady=8)
        foot = tk.Frame(root, bg="#dde6e0", padx=16, pady=4)
        foot.grid(row=4, column=0, sticky="ew")
        self.state = self.label(foot, "Starting modem…", 10, "#dde6e0", INK)
        self.state.pack(side="left")
        tk.Button(foot, text="Modem log", command=self.show_log, relief="flat",
                  bg="#dde6e0", fg=TEAL).pack(side="right")
        root.protocol("WM_DELETE_WINDOW", self.close)
        try:
            self.proc = subprocess.Popen([str(BACKEND), str(config), "--stream"],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         text=True, encoding="utf-8", errors="replace", bufsize=1)
        except OSError as exc:
            self.diagnostics.append(str(exc))
            self.state.config(text="Modem unavailable · See modem log")
            return
        for name, pipe in (("data", self.proc.stdout), ("log", self.proc.stderr)):
            threading.Thread(target=self.reader, args=(name, pipe), daemon=True).start()
        self.timer = root.after(80, self.poll)

    @staticmethod
    def label(parent, text, size, bg, fg, bold=False):
        return tk.Label(parent, text=text, background=bg, foreground=fg,
                        font=("DejaVu Sans", size, "bold" if bold else "normal"), anchor="w")

    @staticmethod
    def button(parent, text, command):
        return tk.Button(parent, text=text, command=command, bg=TEAL, fg=WHITE,
                         activebackground="#004b45", activeforeground=WHITE, relief="flat",
                         padx=14, pady=6, font=("DejaVu Sans", 10, "bold"))

    def reader(self, name, pipe):
        for line in pipe:
            self.events.put((name, ANSI.sub("", line).rstrip("\r\n")))

    def poll(self):
        for _ in range(150):
            try:
                name, line = self.events.get_nowait()
            except queue.Empty:
                break
            if name == "data" and line == "MODEM_READY":
                self.ready = True
                self.state.config(text="Listening  ·  300 baud" + ("" if self.tx_capable else "  ·  Receive only"))
                if self.tx_capable:
                    self.compose.config(state="normal")
            elif name == "data" and line.startswith("[0] ") and ">" in line[4:]:
                self.add(line[4:], queued=False)
            elif line:
                self.diagnostics.append(line)
        if self.proc.poll() is not None:
            self.ready = False
            self.compose.config(state="disabled")
            self.state.config(text="Modem stopped · See modem log")
        self.timer = self.root.after(120, self.poll)

    def add(self, frame, queued):
        source, kind, summary = unpack(frame)
        if not queued:
            self.rx += 1
            self.count.config(text=f"{self.rx} received")
        self.empty.place_forget()
        item = self.tree.insert("", 0, values=(datetime.now(timezone.utc).strftime("%H:%M:%S"),
                                               source, "Queued" if queued else kind, summary))
        self.frames[item] = frame
        if len(self.frames) > 500:
            oldest = next(iter(self.frames))
            self.tree.delete(oldest)
            del self.frames[oldest]

    def selected(self, _event):
        sel = self.tree.selection()
        self.detail.config(state="normal")
        self.detail.delete("1.0", "end")
        if sel:
            self.detail.insert("1.0", self.frames.get(sel[0], ""))
        self.detail.config(state="disabled")

    def show_log(self):
        win = tk.Toplevel(self.root)
        win.title("HF packet modem log")
        box = tk.Text(win, wrap="word", width=76, height=18, padx=10, pady=10)
        box.pack(fill="both", expand=True)
        box.insert("1.0", "\n".join(self.diagnostics) or "No modem diagnostics yet.")
        box.config(state="disabled")
        box.see("end")

    def open_composer(self):
        if self.dialog and self.dialog.winfo_exists():
            self.dialog.lift()
            return
        win = self.dialog = tk.Toplevel(self.root)
        win.title("Compose HF packet")
        win.transient(self.root)
        win.configure(bg=PAPER, padx=18, pady=14)
        win.columnconfigure(1, weight=1)
        kind = tk.StringVar(win, value="Message")
        choice = ttk.Combobox(win, textvariable=kind, values=("Message", "Status", "Raw frame"), state="readonly")
        choice.grid(row=0, column=1, sticky="ew")
        self.label(win, "Type", 11, PAPER, INK).grid(row=0, column=0, sticky="w", padx=(0, 16))
        dest_label = self.label(win, "To callsign", 11, PAPER, INK)
        dest_label.grid(row=1, column=0, sticky="w", pady=12)
        dest = ttk.Entry(win, font=("DejaVu Sans Mono", 11))
        dest.grid(row=1, column=1, sticky="ew", pady=12)
        body_label = self.label(win, "Message", 11, PAPER, INK)
        body_label.grid(row=2, column=0, sticky="nw")
        body = tk.Text(win, height=4, width=25, wrap="word", font=("DejaVu Sans", 12))
        body.grid(row=2, column=1, sticky="ew")
        note = self.label(win, "", 10, PAPER, MUTED)
        note.config(wraplength=370)
        note.grid(row=3, column=0, columnspan=2, sticky="w", pady=8)
        def change(_=None):
            message = kind.get() == "Message"
            dest.config(state="normal" if message else "disabled")
            body_label.config(text=kind.get())
            note.config(text={"Message": "Up to 67 characters. Sent without an acknowledgment request.",
                              "Status": "Broadcast a status report from your station.",
                              "Raw frame": "Enter a TNC2 frame, including its callsign and destination."}[kind.get()])
        def send():
            if not self.ready or not self.tx_capable or self.proc.poll() is not None:
                note.config(text="The modem is unavailable for sending.")
                return
            try:
                frame = make_frame(kind.get(), self.call, dest.get(), body.get("1.0", "end-1c"))
                self.proc.stdin.write(frame + "\n")
                self.proc.stdin.flush()
            except (ValueError, OSError) as exc:
                note.config(text=str(exc))
                return
            self.add(frame, queued=True)
            win.destroy()
        choice.bind("<<ComboboxSelected>>", change)
        change()
        self.button(win, "Cancel", win.destroy).grid(row=4, column=0, sticky="w")
        self.button(win, "Transmit packet", send).grid(row=4, column=1, sticky="e")
        dest.focus_set()

    def close(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    Panel(root, Path(sys.argv[1]))
    root.mainloop()
