from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "provision/lib"))
from fldigi_operator import database, dispatch, get
from fldigi_profiles import fax_tick, read_profile
from rtty_contact import enqueue, recover


class OperatingDesk(TestCase):
    def setUp(self):
        home = TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.db = database(self.home)
        self.addCleanup(self.db.close)

    def test_contact_survives_browser_retry_and_interrupted_queue_move(self):
        qso = dict(call="K1XYZ", sent="579", received="559", utc="2026-01-04T01:20", khz="7040.050")
        enqueue(self.home,qso,"N2ABC",10)
        pending, = self.home.glob("*.adi")
        body = pending.read_text()
        self.assertIn("<FREQ:8>7.040050",body)
        receipt, = (self.home/"rtty").iterdir()
        pending.rename(receipt / pending.name)
        recover(self.home)
        self.assertEqual(body,pending.read_text())
        pending.unlink()  # station uploader delivered this record
        self.assertIn("already", enqueue(self.home,qso,"N2ABC",10)["status"])
        self.assertFalse(list(self.home.glob("*.adi")))
        with self.assertRaises(ValueError):
            enqueue(self.home,dict(qso,received="599"),"N2ABC",10)

    def test_native_profile_is_applied_once(self):
        config = self.home/"fldigi_def.xml"
        source = Path(__file__).resolve().parents[1]/"fixtures/apps/fldigi_def.xml"
        original = source.read_bytes()
        config.write_bytes(original)
        choice = dict(name="HF contact",baud=45.45,shift=170,stop=1.5)
        dispatch(self.db,"profile",choice)
        self.assertEqual(config.read_bytes(),original)
        dispatch(self.db,"startup-profile",{},profile_path=config)
        self.assertEqual(read_profile(config),dict(baud=45.45,shift=170,stop=1.5))
        self.assertEqual(config.read_bytes(),original.replace(b"<RTTYBAUD>0<",b"<RTTYBAUD>1<"))
        config.write_bytes(original)
        dispatch(self.db,"startup-profile",{},profile_path=config)
        self.assertEqual(config.read_bytes(),original)

    def test_midnight_chart_window_never_retunes_an_operator_or_transmitter(self):
        dispatch(self.db,"fax",dict(enabled=True,start="23:55",end="00:15",center=8503900))
        at=datetime(2026,12,9,23,57,tzinfo=timezone.utc)
        mode,ptt,dial = "RTTY", "1", 7040000
        writes=[]
        def cat(*args):
            nonlocal dial
            if args[0]=="t": return [ptt]
            if args[0]=="m": return ["USB","3000"]
            if args[0]=="f": return [str(dial)]
            self.assertEqual(args[0],"F")
            dial=int(args[1]); writes.append(dial); return ["RPRT 0"]
        rpc=SimpleNamespace(main=SimpleNamespace(get_trx_state=lambda:"RX",rx_only=lambda:None),
                            modem=SimpleNamespace(get_name=lambda:mode))
        run=lambda when:fax_tick(self.db,rpc,when,None,cat)
        run(at)
        ptt="0"
        with self.assertRaises(ValueError): run(at)
        mode="WEFAX576"; run(at)
        run(at+timedelta(minutes=8))
        self.assertEqual(writes,[8502000])
        run(at+timedelta(minutes=30))
        self.assertEqual(writes,[8502000,7040000])
        run(at+timedelta(days=1))
        dial=7123456
        run(at+timedelta(days=1,minutes=30))
        self.assertEqual(writes,[8502000,7040000,8502000])
        self.assertIn("operator",get(self.db,"faxStatus",""))


if __name__=="__main__":
    main()
