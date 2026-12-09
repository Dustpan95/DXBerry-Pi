from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"provision/lib"))
from station_planner import config, db_open, due_date, edit, snapshot, tick


class Planner(unittest.TestCase):
    def setUp(self):
        self.db=db_open(":memory:")
        self.addCleanup(self.db.close)
        self.owner="mercurygw";self.epoch=11;self.active=True;self.busy=True;self.exchanges=[]
        self.clock=int(datetime(2026,12,9,12,0,tzinfo=timezone.utc).timestamp())

    def run_cli(self,name,*args,data=None):
        if name=="app":return [{"name":"fldigi","kind":"radio","installed":True}]
        if name=="radio" and args[0]=="status":
            return {"radios":{"bench":{"owner":self.owner,"assignment_epoch":self.epoch}}}
        if name=="radio":
            _,_,old,epoch,new,_=args
            if old!=(self.owner or "-") or int(epoch)!=self.epoch or self.active:return {"changed":False}
            self.owner=new if new!="-" else "";self.epoch+=1;self.active=True
            return {"changed":True,"epoch":self.epoch}
        if name=="gateway" and args[0]=="get":
            return {"live":{"state":"Listening","busy":self.busy,"visit":9,"keyboard":{"session":"new","unavailable":None}}}
        self.exchanges.append((name,args,data));return {}

    def assign(self):
        edit(self.db,"bench","queue",dict(app="fldigi",minutes=10,policy="resume"),self.run_cli,self.clock)

    def test_wait_and_return_after_normal_stop(self):
        self.assign()
        tick(self.db,self.clock,self.run_cli)
        self.assertEqual(self.owner,"mercurygw")
        self.active=False
        tick(self.db,self.clock+30,self.run_cli)
        self.assertEqual(self.owner,"fldigi")
        self.active=False
        tick(self.db,self.clock+60,self.run_cli)
        self.assertEqual(self.owner,"mercurygw")
        self.assertEqual(snapshot(self.db,"bench")["request"]["state"],"complete")

    def test_direct_release_allows_the_queued_assignment(self):
        self.assign()
        self.owner=""; self.epoch+=1; self.active=False
        tick(self.db,self.clock,self.run_cli)
        self.assertEqual(self.owner,"fldigi")

    def test_intervening_owner_change_cancels_a_waiting_request(self):
        for owner,delta in [("mercurygw",2),("",3),("pat",1)]:
            with self.subTest(owner=owner):
                self.owner="mercurygw"; self.epoch=11
                self.assign(); self.owner=owner; self.epoch+=delta; self.active=False
                tick(self.db,self.clock+30,self.run_cli)
                self.assertEqual(self.owner,owner)
                self.assertEqual(snapshot(self.db,"bench")["request"]["state"],"cancelled")

    def test_lost_handoff_reply_does_not_repeat_assignment(self):
        self.assign()
        attempts = []
        def lost_reply(name, *args, data=None):
            if args[0] == "handoff-idle":
                attempts.append(args)
                raise OSError("lost reply")
            return self.run_cli(name, *args, data=data)
        tick(self.db, self.clock, lost_reply)
        tick(self.db, self.clock+30, lost_reply)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(snapshot(self.db,"bench")["request"]["state"],"uncertain")

    def test_reassignment_cancels_return(self):
        self.assign();self.active=False;tick(self.db,self.clock,self.run_cli)
        self.epoch+=2;self.active=False
        tick(self.db,self.clock+30,self.run_cli)
        self.assertEqual(self.owner,"fldigi")

    def test_clear_expire_and_busy_mail(self):
        self.assign();tick(self.db,self.clock+620,self.run_cli)
        self.assertEqual(snapshot(self.db,"bench")["request"]["state"],"expired")
        edit(self.db,"bench","cancel",{},self.run_cli,self.clock)
        self.assertIsNone(snapshot(self.db,"bench")["request"])
        cfg=dict(transport="mail-rms",peer="K1AAA",window=5,zone="UTC",clock="12:00",enabled=True)
        edit(self.db,"bench","schedule",cfg,self.run_cli,self.clock)
        tick(self.db,self.clock,self.run_cli);self.assertFalse(self.exchanges)
        self.busy=False
        for sec in [30,60,360]:tick(self.db,self.clock+sec,self.run_cli)
        self.assertEqual(len(self.exchanges),1)
        self.assertEqual(self.exchanges[0][2]["session"],"new")

    def test_dst_and_midnight(self):
        cfg=config(dict(transport="internet",peer="",window=100,zone="America/Chicago",clock="01:00",enabled=True))
        for hour in (6,7):
            when=datetime(2026,11,1,hour,15,tzinfo=timezone.utc).timestamp()
            self.assertEqual(due_date(cfg,when),"2026-11-01")
        cfg.update(clock="23:55",zone="UTC")
        self.assertEqual(due_date(cfg,self.clock-12*3600),"2026-12-08")


if __name__=="__main__":unittest.main()
