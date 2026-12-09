"""Give native Pat a private data stream for one operator-addressed Mercury contact."""
import asyncio
import contextlib
import fcntl
import json
import os
from pathlib import Path
import shutil
import tempfile


class MailExchange:
    """Pat's VARA host adapter. Only the gateway is allowed to key or tune the radio."""

    def __init__(self, host, peer, p2p):
        self.host, self.peer, self.p2p = host, peer, p2p
        self.control = self.data = self.proc = None
        self.attached = self.closed = False
        self.pending = bytearray()
        self.servers = []
        self.tmp = self.lock = None
        self.ready = asyncio.Event()
        self.contact = None

    async def prepare(self):
        self.binary = shutil.which("pat")
        if not self.binary:
            raise ValueError("Install Pat (Winlink) in Programs first.")
        home = Path.home()
        cfg = home / ".config/pat/config.json"
        account = json.loads(cfg.read_text()) if cfg.is_file() else {}
        call = self.host.c["callsign"]
        if not isinstance(account, dict) or not isinstance(account.get("mycall"), str) or account["mycall"].upper() != call:
            raise ValueError("Set the same callsign in Pat and the Mercury gateway first.")
        if not self.p2p and not account.get("secure_login_password"):
            raise ValueError("Set your secure login password in Pat before calling an RMS.")
        self.mailbox = home / ".local/share/pat/mailbox"
        if not self.mailbox.is_dir() or not os.access(self.mailbox, os.W_OK):
            raise ValueError("Initialize the Pat mailbox in Winlink Mail first.")
        try:
            self.lock = os.open(cfg.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Pat is using this mailbox for another radio session.") from None
            self.tmp = tempfile.TemporaryDirectory(dir=self.host.station.runtime)
            work = Path(self.tmp.name)
            for _ in range(16):
                command = await asyncio.start_server(self.command_client, "127.0.0.1", 0, limit=512)
                port = command.sockets[0].getsockname()[1]
                try:
                    data = await asyncio.start_server(self.data_client, "127.0.0.1", port+1)
                except (OSError, OverflowError):
                    command.close()
                    await command.wait_closed()
                    continue
                self.servers = [command, data]
                break
            else:
                raise ValueError("A private Pat modem endpoint is unavailable.")
            config = {k: account[k] for k in ("mycall", "secure_login_password", "auxiliary_addresses",
                      "locator", "auto_download_size_limit") if k in account}
            config.update(version_reporting_disabled=True, varahf=dict(addr=f"127.0.0.1:{port}",
                          bandwidth=self.host.c["bandwidth"], ptt_ctrl=False))
            (work / "config.json").write_text(json.dumps(config))
            (work / "prehooks").mkdir()
            # Carry across a real Pat account confirmation, preserving its original expiry.
            # First-time account activation stays in Pat's own consent workflow.
            marker = ".account-confirmed_" + call + ".json"
            state = work / "state/pat"
            state.mkdir(parents=True)
            saved = home / ".local/state/pat" / marker
            if saved.is_file():
                shutil.copyfile(saved, state / marker)
            env = dict(os.environ, HOME=str(work), XDG_CONFIG_HOME=str(work/"config"), XDG_DATA_HOME=str(work/"data"),
                       XDG_STATE_HOME=str(work/"state"), XDG_CACHE_HOME=str(work/"cache"))
            url = "varahf:///" + self.peer + ("?p2p=true" if self.p2p else "")
            self.proc = await asyncio.create_subprocess_exec(self.binary, "--config", str(work/"config.json"),
                "--mbox", str(self.mailbox), "--log", str(work/"pat.log"), "--event-log", str(work/"events"),
                "--prehooks", str(work/"prehooks"), "connect", url, env=env, cwd=work,
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            try:
                await asyncio.wait_for(self.ready.wait(), 15)
            except asyncio.TimeoutError:
                raise ValueError("Pat did not start the exchange. Open Pat to confirm the account, then retry.") from None
            if self.proc.returncode is not None or not self.control or not self.data:
                raise ValueError("Pat did not open the requested mail session. Check the account settings.")
        except BaseException:
            await self.close()
            raise

    async def command_client(self, reader, writer):
        if self.control or self.closed:
            writer.close()
            return
        self.control = writer
        try:
            while not self.closed:
                cmd = (await reader.readuntil(b"\r"))[:-1].decode("ascii")
                local = self.host.c["callsign"]
                if cmd == "VERSION":
                    self.send_control("VERSION " + (self.host.version or "Mercury"))
                elif cmd == f"CONNECT {local} {self.peer}" and not self.ready.is_set():
                    self.ready.set()  # The operator's request handler rechecks the actual radio before dialing.
                elif cmd in ("DISCONNECT", "ABORT"):
                    if self.host.mail is self:
                        self.host.hangup()
                elif cmd in ("PUBLIC ON", "COMPRESSION TEXT", "LISTEN OFF", f"MYCALL {local}",
                             "BW"+str(self.host.c["bandwidth"]), "P2P SESSION", "WINLINK SESSION"):
                    self.send_control("OK")
                else:
                    self.send_control("WRONG")
        except (OSError, UnicodeError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        finally:
            self.control = None
            writer.close()
            self.lost_client()

    def send_control(self, line):
        if self.control:
            self.control.write(line.encode("ascii", "replace") + b"\r")

    async def data_client(self, reader, writer):
        if self.data or self.closed:
            writer.close()
            return
        self.data = writer
        try:
            while chunk := await reader.read(8192):
                if not self.attached or self.host.mail is not self or self.host.stopping:
                    break
                self.host.data.write(chunk)
                await self.host.data.drain()
                self.host.stats["tx_bytes"] += len(chunk)
        except (ConnectionError, OSError):
            pass
        finally:
            self.data = None
            writer.close()
            self.lost_client()

    def lost_client(self):
        if self.host.mail is self and not self.closed:
            self.host.hangup()

    def native_control(self, line):
        if line.startswith("CONNECTED "):
            self.attached = True
        if self.attached and (line.startswith(("BUFFER ", "CONNECTED ")) or line in ("DISCONNECTED", "IAMALIVE")):
            self.send_control(line)
        if self.attached and self.pending and self.data:
            self.data.write(self.pending)
            self.pending.clear()

    def receive(self, chunk):
        if self.attached and self.data and self.data.transport.get_write_buffer_size() < 131072:
            self.data.write(chunk)
        elif not self.attached and len(self.pending)+len(chunk) <= 32768:
            self.pending.extend(chunk)
        else:
            self.host.hangup()

    def record_event(self):
        if not self.contact or not self.tmp:
            return
        # Pat's private event file can contain account details, so persist only counts and success.
        path = Path(self.tmp.name) / "events"
        result = {}
        if path.exists() and path.stat().st_size <= 1024 * 1024:
            for raw in path.read_bytes().splitlines():
                try:
                    event = json.loads(raw)
                except (ValueError, UnicodeError):
                    continue
                if isinstance(event, dict) and event.get("what") == "exchange":
                    result = {"mail_success": event.get("success") is True}
                    for field in ("sent", "received"):
                        items = event.get(field)
                        if items is None or isinstance(items, list):
                            result["mail_" + field] = len(items or [])
        with self.host.station.database() as db:
            row = db.execute("SELECT stats FROM contacts WHERE id=?", (self.contact,)).fetchone()
            if row:
                stats = json.loads(row[0])
                stats.update(result)
                label = "Mail exchange complete" if result.get("mail_success") else "Mail exchange incomplete"
                db.execute("UPDATE contacts SET result=?,stats=? WHERE id=?", (label, json.dumps(stats), self.contact))

    async def close(self, graceful=False):
        if self.closed:
            return
        self.closed = True
        try:
            if self.proc and self.proc.returncode is None:
                if graceful:
                    with contextlib.suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(self.proc.wait(), 5)
                if self.proc.returncode is None:
                    with contextlib.suppress(ProcessLookupError):
                        self.proc.kill()
                    await self.proc.wait()
        finally:
            for server in self.servers:
                server.close()
            for stream in (self.control, self.data):
                if stream:
                    stream.close()
            if self.lock is not None:
                os.close(self.lock)
            if self.tmp:
                try:
                    self.record_event()
                finally:
                    self.tmp.cleanup()
