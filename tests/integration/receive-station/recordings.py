"""Exercise the production recording store and installed native decoder against quiet I/Q."""
import base64
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, "/opt/dxberry/lib")
from receiver_recordings import CHUNK, operate


class Recordings(unittest.TestCase):
    def test_riverhead_recorded_ground_station(self):
        raw = Path("/tmp/riverhead.i16").read_bytes()
        with tempfile.TemporaryDirectory() as td:
            def run(action, **kw):
                return operate(Path(td),"hfdl",{"action":action,**kw})
            key = run("begin",name="riverhead.i16",size=len(raw))["id"]
            for offset in range(0,len(raw),CHUNK):
                run("chunk",id=key,offset=offset,data=base64.b64encode(raw[offset:offset+CHUNK]).decode())
            reply=run("decode",id=key,format="CS16",rate=24000,center=21931,channel=21931)
            self.assertGreaterEqual(reply["count"],1)
            frames = [json.loads(line)["hfdl"] for line in base64.b64decode(reply["page"]["data"]).splitlines()]
            self.assertTrue(any(frame.get("spdu",{}).get("frame_index")==2397 and
                                frame["spdu"]["src"]["id"]==4 and not frame["spdu"]["err"] for frame in frames),frames)
            print("Decoded the recorded Riverhead ground station, ID 4, TDMA frame 2397.",flush=True)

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
