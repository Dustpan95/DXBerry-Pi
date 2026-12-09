import base64
from pathlib import Path
import sys
import tempfile
import unittest
import struct
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "provision/lib"))
from fldigi_images import CHUNK, SIGNATURE, operate


def png():
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    rows = b"".join(b"\0" + bytes([line % 256]) * 800 for line in range(400))
    return SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB",800,400,8,0,0,0,0)) + chunk(b"IDAT", zlib.compress(rows, 0)) + chunk(b"IEND", b"")


class Images(unittest.TestCase):
    def test_reassemble_and_reject_stale_or_external_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            root = home / ".fldigi-bench"
            folder = root / "images"
            folder.mkdir(parents=True)
            saved = folder / "WX chart.png"
            raw = png()
            saved.write_bytes(raw)
            (folder / "broken.png").write_bytes(b"broken")
            (folder / "external.png").symlink_to(home / "offsite.png")
            (home / "offsite.png").write_bytes(raw)
            (root / "fldigi_def.xml").write_text("<cfg><!-- display \x07 --><WEFAXSAVEDIR>" + tmp + "</WEFAXSAVEDIR></cfg>")
            listing = operate(root, "pictures", {})
            self.assertEqual(listing["total"], 1)
            self.assertTrue(listing["note"])
            item, = listing["images"]
            self.assertEqual((item["width"], item["height"]), (800,400))
            def read(offset):
                return base64.b64decode(operate(root, "picture", dict(item, offset=offset))["data"])
            self.assertEqual(read(0)+read(CHUNK), raw)
            saved.write_bytes(raw + b"new")
            with self.assertRaises(ValueError):
                read(0)
            with self.assertRaises(ValueError):
                operate(root, "picture", dict(item, name="../offsite.png"))


if __name__ == "__main__":
    unittest.main()
