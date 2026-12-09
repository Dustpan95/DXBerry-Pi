"""Read Pat's B2 mailbox and atomically queue messages composed by native Pat."""
import base64
import contextlib
import email.policy
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from email.parser import BytesHeaderParser
from pathlib import Path

import winlink_files as files

FOLDERS = ("in", "out", "sent", "archive")
MID = re.compile(r"[0-9A-Za-z_-]{1,48}")
CALL = re.compile(r"[A-Z0-9]{1,10}(?:-[0-9]{1,2})?")
ADDRESS = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}(?:@[A-Za-z0-9][A-Za-z0-9.-]{0,126})?")
LIMIT = 24 * 1024


def profile(fallback):
    config = Path.home() / ".config/pat/config.json"
    configured = json.loads(config.read_text()).get("mycall") if config.exists() else ""
    if configured and not isinstance(configured, str):
        raise ValueError("The callsign in Pat’s configuration is invalid.")
    call = (configured or fallback).upper()
    if not CALL.fullmatch(call):
        raise ValueError("Set your callsign in the station profile or Pat first.")
    return call


def account_view(path, cfg, fallback):
    revision = str(path.stat().st_mtime_ns) if path.exists() else ""
    return dict(call=cfg.get("mycall") or fallback, has_password=bool(cfg.get("secure_login_password")),
                revision=revision)


def account(action, fallback, data):
    path = Path.home() / ".config/pat/config.json"
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        if action == "set-account":
            try:
                fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Finish the active Pat session before editing the account.") from None
        cfg = json.loads(path.read_text()) if path.exists() else {}
        if not isinstance(cfg, dict):
            raise ValueError("Pat's existing configuration is invalid.")
        current = account_view(path, cfg, fallback)
        if action == "account":
            return current
        call, password = data.get("call"), data.get("password", "")
        if not isinstance(call, str) or not CALL.fullmatch(call) or not isinstance(password, str) or len(password) > 128 or (password and not password.isprintable()):
            raise ValueError("Enter a callsign and a valid Winlink secure login password.")
        if data.get("revision") != current["revision"]:
            raise ValueError("Pat settings changed. Reopen the account before saving.")
        if call != current["call"] and current["has_password"] and not password:
            raise ValueError("Enter the password for the new callsign.")
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            work = Path(tmp)
            if not path.exists():
                init = work / "defaults.json"
                subprocess.run(["pat", "--config", str(init), "--log", str(work/"pat.log"), "--event-log", str(work/"events"),
                                "mps", "list"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=8)
                if not init.is_file():
                    raise ValueError("Pat could not initialize its configuration.")
                cfg = json.loads(init.read_text())
            cfg["mycall"] = call
            if password:
                cfg["secure_login_password"] = password
            saved = work / "account.json"
            with saved.open("x") as stream:
                os.fchmod(stream.fileno(), 0o600)
                json.dump(cfg, stream, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            saved.replace(path)
            syncdir(path.parent)
        return account_view(path, cfg, fallback)
    finally:
        os.close(directory)


def message(path, body=False, attachment=None):
    with path.open("rb") as stream:
        lines = bytearray()
        while len(lines) < 32768:
            line = stream.readline(32769 - len(lines))
            if line in (b"\n", b"\r\n"):
                break
            if not line:
                raise ValueError("Incomplete message header.")
            lines.extend(line)
        else:
            raise ValueError("Message header exceeds the display limit.")
        header = BytesHeaderParser(policy=email.policy.default).parsebytes(lines)
        size = int(header.get("Body", "0"))
        if size < 0 or stream.tell() + size > path.stat().st_size:
            raise ValueError("Incomplete message body.")
        body_start = stream.tell()
        if body or attachment is not None:
            parts = files.sections(stream, size, [str(it) for it in header.get_all("File", [])])
            stream.seek(body_start)
        if attachment is not None:
            index, off = attachment.get("index"), attachment.get("offset")
            if type(index) is not int or not 0 <= index < len(parts) or type(off) is not int:
                raise ValueError("Invalid attachment.")
            name, length, start = parts[index]
            if not 0 <= off <= length:
                raise ValueError("Invalid attachment position.")
            stream.seek(start+off)
            block = stream.read(min(files.CHUNK, length-off))
            return dict(name=name,size=length,offset=off,data=base64.b64encode(block).decode())
        row = dict(mid=path.stem, date=str(header.get("Date", "")),
                   subject=str(header.get("Subject", "")), sender=str(header.get("From", "")),
                   to=[str(it) for it in header.get_all("To", [])],
                   files=[str(it) for it in header.get_all("File", [])], size=size)
        if body:
            row["attachments"] = [dict(name=n,size=l) for n,l,_ in parts]
            data = stream.read(min(size, LIMIT))
            try:
                row["body"] = data.decode(header.get_content_charset() or "iso-8859-1", "replace")
            except (LookupError, ValueError):
                row["body"] = data.decode("iso-8859-1")
            row["truncated"] = size > LIMIT
        return row


def listing(directory, page):
    if not isinstance(page, int) or isinstance(page, bool) or not 0 <= page < 100000:
        raise ValueError("Invalid mailbox page.")
    entries = []
    for path in directory.glob("*.b2f"):
        if not MID.fullmatch(path.stem):
            continue
        try:
            entries.append((path.stat().st_mtime_ns, path))
        except FileNotFoundError:
            pass
    entries.sort(reverse=True)
    rows = []
    for _, path in entries[page * 25:page * 25 + 25]:
        try:
            rows.append(message(path))
        except (OSError, ValueError):
            rows.append({"mid": path.stem, "subject": "Message unavailable", "to": []})
    return dict(messages=rows, total=len(entries), page=page)


def syncdir(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)



@contextlib.contextmanager
def locked_draft(root):
    directory = root / ".dxberry-drafts"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield directory / "draft.json"


def current_draft(path):
    return json.loads(path.read_text()) if path.exists() else {"revision": "", "to": "", "subject": "", "body": ""}


def peer_delivery(data):
    selected = data.get("p2p_only", False)
    if not isinstance(selected, bool):
        raise ValueError("Select a valid delivery method.")
    return selected


def save_draft(root, data):
    fields = {key: data.get(key) for key in ("to", "subject", "body")}
    if not all(isinstance(v, str) for v in fields.values()) or len(fields["to"]) > 180 or len(fields["subject"]) > 128 or len(fields["body"].encode()) > LIMIT:
        raise ValueError("Draft exceeds the permitted size.")
    with locked_draft(root) as path:
        if current_draft(path)["revision"] != data.get("revision"):
            raise ValueError("Another window saved a newer draft. Reopen Compose to load it.")
        attachment = files.descriptor(data.get("attachment"))
        if attachment and not files.saved_path(root, attachment).exists():
            raise ValueError("Finish uploading the attachment before saving.")
        result = dict(fields, attachment=attachment, p2p_only=peer_delivery(data), revision=secrets.token_hex(16))
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as fp:
            json.dump(result, fp)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(fp.name, path)
        syncdir(path.parent)
        return result


def clear_submitted_draft(root, data):
    with locked_draft(root) as path:
        previous = current_draft(path)
        if previous["revision"] and previous["revision"] == data["id"] and previous.get("attachment") == data.get("attachment") and peer_delivery(previous) == peer_delivery(data) and all(previous[k] == data[k] for k in ("to", "subject", "body")):
            path.unlink()
            syncdir(path.parent)


def queue(root, call, data):
    token, to, subject, body = (data.get(key) for key in ("id", "to", "subject", "body"))
    if not all(isinstance(value, str) for value in (token, to, subject, body)):
        raise ValueError("Enter a recipient, subject and message.")
    if not re.fullmatch(r"[0-9a-f]{32}", token) or not ADDRESS.fullmatch(to):
        raise ValueError("Invalid message reference or recipient.")
    if (not subject.strip() or len(subject.encode()) > 128 or not subject.isprintable()
            or not body.strip() or len(body.encode()) > LIMIT or "\x00" in body):
        raise ValueError("Use a single-line subject and a message of up to 24 KiB.")
    p2p = peer_delivery(data)
    if p2p and not CALL.fullmatch(to.upper()):
        raise ValueError("Enter the peer station’s callsign for direct delivery.")
    content = [to, subject, body]
    if p2p:
        content.append("p2p-only")
    attachment = files.descriptor(data.get("attachment"))
    if attachment:
        content.append(attachment)
    digest = hashlib.sha256(json.dumps(content, ensure_ascii=True).encode()).hexdigest()
    ledger = root / ".dxberry-queue"
    ledger.mkdir(mode=0o700, parents=True, exist_ok=True)
    out = root / "out"
    out.mkdir(mode=0o700, exist_ok=True)
    record = ledger / token
    with (ledger / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not record.exists():
            with tempfile.TemporaryDirectory(dir=ledger) as tmp:
                work = Path(tmp)
                # A private, minimal profile and private logs keep the running Pat
                # process's truncated-on-start log, rig configuration and mailbox intact.
                cfg = work / "config.json"
                cfg.write_text(json.dumps({"mycall": call}))
                attach_args = []
                if attachment:
                    original = files.saved_path(root, attachment)
                    if not original.is_file() or original.stat().st_size != attachment["size"]:
                        raise ValueError("Select the attachment again before queuing.")
                    attachments = work / "attachments"
                    attachments.mkdir()
                    linked = attachments / attachment["name"]
                    os.link(original, linked)
                    attach_args = ["--attachment", str(linked)]
                args = ["pat", "--config", str(cfg), "--mbox", str(work / "mailbox"),
                        "--log", str(work / "compose.log"), "--event-log", str(work / "events"),
                        "compose", *attach_args, *(["--p2p-only"] if p2p else []), "--subject", subject, "--", to]
                done = subprocess.run(args, input=body.encode(), capture_output=True, timeout=15)
                items = list((work / "mailbox" / call / "out").glob("*.b2f"))
                if done.returncode or len(items) != 1 or not MID.fullmatch(items[0].stem):
                    raise ValueError("Pat could not compose this message. Your existing outbox is unchanged.")
                mid = items[0].stem
                stage = work / "ready"
                stage.mkdir(mode=0o700)
                items[0].rename(stage / "message")
                (stage / "receipt").write_text(json.dumps([digest, mid]))
                for file in stage.iterdir():
                    with file.open("rb") as fp:
                        os.fsync(fp.fileno())
                syncdir(stage)
                stage.rename(record)
                syncdir(ledger)
        saved, mid = json.loads((record / "receipt").read_text())
        if saved != digest:
            raise ValueError("This submission already belongs to a different message.")
        if (record / "message").exists():
            dest = out / (mid + ".b2f")
            if dest.exists():
                raise ValueError("Pat already has another message with this ID.")
            (record / "message").rename(dest)
            syncdir(out)
            syncdir(record)
    clear_submitted_draft(root, data)
    return {"mid": mid, "queued": True}


def dispatch(action, fallback, data):
    if not isinstance(data, dict):
        raise ValueError("Invalid mailbox request.")
    if action in ("account", "set-account"):
        return account(action, fallback, data)
    call = profile(fallback)
    root = Path.home() / ".local/share/pat/mailbox" / call
    if action == "upload":
        return files.upload(root, data)
    if action == "draft":
        return current_draft(root / ".dxberry-drafts" / "draft.json")
    if action == "save":
        return save_draft(root, data)
    if action == "queue":
        return queue(root, call, data)
    folder = data.get("folder", "in")
    if folder not in FOLDERS:
        raise ValueError("Invalid mailbox folder.")
    if action == "list":
        return dict(call=call, gateways=os.getenv("DXB_MAIL_GATEWAYS", "").split(), radio=os.environ.get("DXB_PAT_ACTIVE", ""), **listing(root / folder, data.get("page", 0)))
    mid = data.get("mid")
    if action not in ("read", "attachment") or not isinstance(mid, str) or not MID.fullmatch(mid):
        raise ValueError("Invalid message reference.")
    return message(root / folder / (mid + ".b2f"), body=True, attachment=data if action == "attachment" else None)


if __name__ == "__main__":
    try:
        os.umask(0o077)
        if not shutil.which("pat"):
            raise ValueError("Install Pat (Winlink) in Programs first.")
        data = sys.stdin.buffer.read(48 * 1024 + 1)
        if len(data) > 48 * 1024:
            raise ValueError("Message exceeds the size limit.")
        print(json.dumps(dispatch(sys.argv[1], sys.argv[2], json.loads(data or b"{}"))))
    except FileNotFoundError:
        sys.exit("This message has moved. Refresh the mailbox.")
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
