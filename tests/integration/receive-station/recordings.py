"""Exercise the production recording store and installed native decoder against quiet I/Q."""
import base64
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, "/opt/dxberry/lib")
from receiver_recordings import CHUNK, operate


class Recordings(unittest.TestCase):
    def test_upload_resume_decode_and_remove(self):
        with tempfile.TemporaryDirectory() as td:
            def run(action, **kw):
                return operate(Path(td), "hfdl", {"action":action, **kw})
            with self.assertRaises(ValueError):
                run("begin", name="../bad", size=10)
            size = 144000
            key = run("begin",name="air.cs16",size=size)["id"]
            chunk = base64.b64encode(bytes(CHUNK)).decode()
            self.assertEqual(run("chunk",id=key,offset=0,data=chunk)["received"],CHUNK)
            self.assertEqual(run("chunk",id=key,offset=0,data=chunk)["received"],CHUNK)
            with self.assertRaises(ValueError):
                run("decode",id=key)
            run("chunk",id=key,offset=CHUNK,data=base64.b64encode(bytes(size-CHUNK)).decode())
            args = dict(id=key,format="CS16",rate=12000,center=10000,channel=10500)
            with self.assertRaises(ValueError):
                run("decode",**args)
            args["channel"] = 10000
            self.assertEqual(run("decode",**args)["count"],0)
            self.assertTrue(run("list")["items"][0]["decoded"])
            self.assertEqual(run("page",id=key,offset=0),dict(data="",next=0,done=True))
            run("remove",id=key)
            self.assertEqual(run("list")["items"],[])


if __name__ == "__main__":
    unittest.main()
