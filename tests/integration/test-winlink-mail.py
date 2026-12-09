"""Round trip with the packaged Pat client inside an isolated, radio-free container."""
import base64
import concurrent.futures
import hashlib
import json
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "provision/lib"))
from winlink_mail import dispatch


def run():
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        os.environ["HOME"] = tmp
        cfg = home / ".config/pat/config.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({"mycall": "N0CALL", "version_reporting_disabled": True}))
        original = cfg.read_bytes()
        payload = dict(id="5a" * 16, to="N0CALL-2", subject="Field test", body="Portable station ready.")
        assert dispatch("list", "", {"folder": "in"})["total"] == 0
        assert dispatch("draft", "", {})["revision"] == ""
        draft = dispatch("save", "", dict(payload, revision=""))
        assert dispatch("draft", "", {})["body"] == payload["body"]
        try:
            dispatch("save", "", dict(payload, revision="", body="Stale draft"))
        except ValueError:
            pass
        else:
            raise AssertionError("Concurrent draft edit overwrote the newer version")
        payload["id"] = draft["revision"]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            ids = list(pool.map(lambda _: dispatch("queue", "", payload)["mid"], range(2)))
        assert ids[0] == ids[1]
        assert dispatch("draft", "", {})["revision"] == ""
        mid = ids[0]
        assert dispatch("list", "", {"folder": "out"})["total"] == 1
        record = dispatch("read", "", {"folder": "out", "mid": mid})
        assert record["body"].strip() == payload["body"] and record["to"] == ["N0CALL-2"], record
        for action, request in (("queue", dict(payload, subject="different")), ("read", {"folder": "..", "mid": mid}),
                                ("read", {"folder": "out", "mid": "../another"})):
            try:
                dispatch(action, "", request)
            except ValueError:
                pass
            else:
                raise AssertionError("Unsafe or duplicate operation accepted")
        app = subprocess.Popen(["pat", "http", "--addr", "127.0.0.1:18180"])
        try:
            for _ in range(50):
                try:
                    with urllib.request.urlopen("http://127.0.0.1:18180/api/mailbox/out/" + mid, timeout=1) as resp:
                        native = json.load(resp)
                    break
                except OSError:
                    time.sleep(.1)
            else:
                raise AssertionError("Native Pat did not return the queued message")
            assert native["MID"] == mid and native["Subject"] == payload["subject"] and native["Body"].strip() == payload["body"], native
        finally:
            app.terminate()
            try:
                app.wait(5)
            except subprocess.TimeoutExpired:
                app.kill()
                app.wait()
        assert cfg.read_bytes() == original
        root = home / ".local/share/pat/mailbox/N0CALL"
        (root / "out" / (mid + ".b2f")).rename(root / "sent" / (mid + ".b2f"))
        assert dispatch("queue", "", payload)["mid"] == mid
        assert dispatch("list", "", {"folder": "out"})["total"] == 0
        binary = bytes(range(256))*90
        file = dict(name="Field map.bin",size=len(binary),sha256=hashlib.sha256(binary).hexdigest())
        for offset in (0,0,16384):
            part = dict(file=file,offset=offset,data=base64.b64encode(binary[offset:offset+16384]).decode())
            status = dispatch("upload","",part)
        assert status["ready"] and status["offset"] == len(binary)
        peer = dict(payload, p2p_only=True, id="ab"*16, attachment=file)
        direct = dispatch("queue", "", peer)["mid"]
        info = dispatch("read","",{"folder":"out","mid":direct})
        assert info["attachments"] == [{"name":file["name"],"size":len(binary)}]
        recovered = b""
        while len(recovered) < len(binary):
            piece = dispatch("attachment","",dict(folder="out",mid=direct,index=0,offset=len(recovered)))
            recovered += base64.b64decode(piece["data"])
        assert recovered == binary
        assert b"x-p2ponly: true" in (root/"out"/(direct+".b2f")).read_bytes().lower()
        try:
            dispatch("queue", "", dict(peer, p2p_only=False))
        except ValueError:
            pass
        else:
            raise AssertionError("Changed delivery reused an existing submission ID")
        account = dispatch("account", "", {})
        saved = dispatch("set-account", "", dict(call="N0CALL", revision=account["revision"], password="example123"))
        assert saved["has_password"] and "example123" not in json.dumps(saved)
        assert json.loads(cfg.read_text())["version_reporting_disabled"]
        assert cfg.stat().st_mode & 0o777 == 0o600
        fd = os.open(cfg.parent, os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                dispatch("set-account", "", dict(call="N0CALL", revision=saved["revision"]))
            except ValueError as exc:
                assert "active Pat" in str(exc)
            else:
                raise AssertionError("Active account lock was ignored")
        finally:
            os.close(fd)
        cfg.unlink()
        initial = dispatch("set-account", "N0CALL", dict(call="N0CALL", revision=""))
        assert initial["call"] == "N0CALL" and "ardop" in json.loads(cfg.read_text())
        print("Offline compose, retry and read matched Pat's native mailbox. No radio or modem was started.")


if __name__ == "__main__":
    run()
