"""Bounded station file shelves and an adapter to Mercury's native cleartext RaptorQ codec."""
import base64
from contextlib import closing
import ctypes as C
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time

LIMIT = 16*1024
ASSET = Path(__file__).resolve().parents[1]/"share/mercury-broadcast.so"


def shelf(st):
    db=sqlite3.connect(st.home/"files.db", timeout=4)
    db.row_factory=sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS files (id TEXT NOT NULL, box TEXT NOT NULL, name TEXT NOT NULL,
                  utc INTEGER NOT NULL, peer TEXT NOT NULL, data BLOB NOT NULL, PRIMARY KEY(id,box))""")
    return db


def save(st, name, data, box, peer=""):
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ ()+-]{0,79}",name) or not 0<len(data)<=LIMIT:
        raise ValueError("Use a plain filename and a file of 1 byte to 16 KiB.")
    ident=hashlib.sha256(name.encode()+b"\0"+data).hexdigest()
    with closing(shelf(st)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM files WHERE id=? AND box=?",(ident,box)).fetchone():
            count,size=db.execute("SELECT COUNT(*),COALESCE(SUM(length(data)),0) FROM files WHERE box=?",(box,)).fetchone()
            if count>=64 or size+len(data)>512*1024:
                raise ValueError("The station file shelf is full. Remove a file to make room.")
            db.execute("INSERT INTO files VALUES(?,?,?,?,?,?)",(ident,box,name,int(time.time()),peer,data))
    return ident


def lookup(st, ident,box):
    if not isinstance(ident,str) or not re.fullmatch("[a-f0-9]{64}",ident) or box not in ("received","outgoing"):
        raise ValueError("Choose a station file.")
    with closing(shelf(st)) as db:
        row=db.execute("SELECT * FROM files WHERE id=? AND box=?",(ident,box)).fetchone()
    if not row:
        raise ValueError("This file is no longer on the shelf.")
    return row


def local(st,data):
    op=data.get("action")
    flag=st.home/"accept-files"
    if op=="accept":
        if type(data.get("enabled")) is not bool:
            raise ValueError("Choose whether to accept addressed files.")
        if data["enabled"]:
            flag.touch(mode=0o600)
        else:
            flag.unlink(missing_ok=True)
        return {"enabled":flag.is_file()}
    if op=="list":
        with closing(shelf(st)) as db:
            return {"accept":flag.is_file(), "files":[dict(row) for row in db.execute("SELECT id,box,name,utc,peer,length(data) AS bytes FROM files ORDER BY utc DESC,name")]}
    if op=="stage":
        raw=data.get("data")
        if not isinstance(raw,str) or len(raw)>4*((LIMIT+2)//3):
            raise ValueError("The file exceeds 16 KiB.")
        return {"id":save(st,data.get("name"),base64.b64decode(raw,validate=True),"outgoing")}
    row=lookup(st,data.get("id"),data.get("box"))
    if op=="download":
        return {"name":row["name"],"data":base64.b64encode(row["data"]).decode()}
    if op=="remove":
        with closing(shelf(st)) as db,db:
            db.execute("DELETE FROM files WHERE id=? AND box=?",(row["id"],row["box"]))
        return {"ok":True}
    raise ValueError("Unknown station file operation.")


class Codec:
    def __init__(self,path=ASSET):
        self.lib=C.CDLL(str(path))
        ptr,size,string,integer=C.c_void_p,C.c_size_t,C.c_char_p,C.c_int
        signatures={
            "bcast_file_tx_open_mem":(ptr,[string,ptr,size,integer,integer,integer,ptr,size]),
            "bcast_file_tx_next":(integer,[ptr,ptr,size]),"bcast_file_tx_close":(None,[ptr]),
            "bcast_file_rx_open":(ptr,[integer,string,ptr,size]),"bcast_file_rx_close":(None,[ptr]),
            "bcast_file_rx_frame":(integer,[ptr,ptr,size]),"bcast_file_rx_last_path":(string,[ptr]),
            "bcast_file_rx_last_name":(string,[ptr]),"bcast_file_mode_frame_size":(integer,[integer]),
        }
        for name,(ret,args) in signatures.items():
            fn=getattr(self.lib,name);fn.restype=ret;fn.argtypes=args

    def frames(self,name,data,cycles):
        err=C.create_string_buffer(200)
        tx=self.lib.bcast_file_tx_open_mem(name.encode(), data,len(data),1,cycles,0,err,len(err))
        if not tx:
            raise ValueError(err.value.decode(errors="replace"))
        try:
            buf=C.create_string_buffer(126)
            while True:
                n=self.lib.bcast_file_tx_next(tx,buf,len(buf))
                if n==0: break
                if n!=len(buf):
                    raise ValueError("The installed codec returned an invalid DATAC3 frame.")
                yield buf.raw
        finally:
            self.lib.bcast_file_tx_close(tx)


class Receiver:
    def __init__(self,codec,station):
        self.codec,self.station=codec,station
        self.temp=tempfile.TemporaryDirectory(dir=station.runtime)
        err=C.create_string_buffer(200)
        self.rx=codec.lib.bcast_file_rx_open(1,os.fsencode(self.temp.name),err,len(err))
        if not self.rx:
            self.temp.cleanup()
            raise ValueError(err.value.decode(errors="replace"))

    def feed(self,frame):
        if len(frame)!=126 or frame[0]>>5!=3 or not 0<int.from_bytes(frame[1:4],"little")<=LIMIT+85:
            return
        lib=self.codec.lib
        if lib.bcast_file_rx_frame(self.rx,frame,len(frame))!=2:
            return
        path=Path(os.fsdecode(lib.bcast_file_rx_last_path(self.rx)))
        if not path.is_absolute():
            path=Path(self.temp.name)/path
        if path.parent.resolve()!=Path(self.temp.name).resolve() or path.is_symlink():
            raise ValueError("Received filename outside the station spool.")
        try:
            name=os.fsdecode(lib.bcast_file_rx_last_name(self.rx))
            if path.stat().st_size<=LIMIT:
                save(self.station,name,path.read_bytes(),"received")
        finally:
            path.unlink(missing_ok=True)

    def close(self):
        self.codec.lib.bcast_file_rx_close(self.rx)
        self.temp.cleanup()


class Direct:
    """A negotiated cleartext file inside an already-addressed DXBerry keyboard or board contact."""
    def __init__(self,host):
        self.h=host
        self.rx=self.tx=None
        self.notice=""
        self.received_offers=0

    def reset(self):
        self.received_offers=0
        if self.rx or self.tx:
            self.notice="Contact ended before file delivery was confirmed."
        self.rx=self.tx=None

    def write(self,line):
        payload=("DXBF1 "+line+"\r").encode("ascii")
        self.h.data.write(payload)
        self.h.stats["tx_bytes"]+=len(payload)

    def offer(self,ident):
        h=self.h
        if self.rx or self.tx or h.mail or h.stopping or not h.peer or not h.keyboard.active or not h.stats.get("connected"):
            raise ValueError("Join or connect a keyboard contact first.")
        row=lookup(h.station,ident,"outgoing")
        self.tx=dict(name=row["name"],data=row["data"],sha=hashlib.sha256(row["data"]).hexdigest(),sent=False)
        self.write(f"OFFER {self.tx['sha']} {len(row['data'])} {row['name']}")
        self.notice="Waiting for "+h.peer+" to accept "+row["name"]+"."

    def line(self,text):
        if not text.startswith("DXBF1 "):
            return False
        verb,_,rest=text[6:].partition(" ")
        h=self.h
        if verb=="OFFER" and not self.tx and not self.rx:
            parts=rest.split(" ",2)
            if len(parts)!=3 or not re.fullmatch("[0-9a-f]{64}",parts[0]) or not re.fullmatch("[0-9]{1,5}",parts[1]) or not 0<int(parts[1])<=LIMIT or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ ()+-]{0,79}",parts[2]):
                return True
            if not (h.station.home/"accept-files").is_file() or self.received_offers >= 4:
                return True
            self.received_offers += 1
            self.rx=dict(sha=parts[0],length=int(parts[1]),name=parts[2],data=bytearray())
            self.write("READY "+parts[0]); self.notice="Receiving "+parts[2]+" from "+h.peer+"."
        elif verb=="READY" and self.tx and not self.tx["sent"] and rest==self.tx["sha"]:
            self.tx["sent"]=True
            body=self.tx["data"]
            for i in range(0,len(body),120):
                self.write("DATA "+base64.b64encode(body[i:i+120]).decode())
            self.write("END "+rest)
            self.notice="File submitted. Waiting for the receiver's SHA-256 receipt."
        elif verb=="DATA" and self.rx:
            try:
                if len(rest)>160:
                    raise ValueError()
                data=base64.b64decode(rest,validate=True)
                if not data or len(self.rx["data"])+len(data)>self.rx["length"]:
                    raise ValueError()
                self.rx["data"].extend(data)
            except ValueError:
                self.rx=None
                self.notice="Invalid file data. Transfer discarded."
        elif verb=="END" and self.rx and rest==self.rx["sha"]:
            item,self.rx=self.rx,None
            body=bytes(item["data"])
            try:
                if len(body)!=item["length"] or hashlib.sha256(body).hexdigest()!=rest:
                    raise ValueError("Checksum mismatch.")
                save(h.station,item["name"],body,"received",h.peer)
            except (OSError,ValueError,sqlite3.Error):
                self.write("DECLINE "+rest)
                self.notice="File could not be verified or saved."
            else:
                self.write("RECEIVED "+rest)
                self.notice="Verified and saved "+item["name"]+"."
        elif verb in ("DECLINE","RECEIVED") and self.tx and rest==self.tx["sha"]:
            self.notice=("Receiver confirmed " if verb=="RECEIVED" and self.tx["sent"] else "Receiver declined ")+self.tx["name"]+"."
            self.tx=None
        return True
