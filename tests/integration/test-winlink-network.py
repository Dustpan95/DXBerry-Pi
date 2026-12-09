"""An actual Pat peer exchanges an attachment through the Internet-mail worker without RF."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"provision/lib"))
from winlink_network import channels, directory, exchange, history, ledger


def setup(home, call):
    cfg=home/".config/pat/config.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(json.dumps(dict(mycall=call,locator="FN31",version_reporting_disabled=True,
        auto_download_size_limit=32768,telnet={"listen_addr":"127.0.0.1:18774","password":""})))
    box=home/".local/share/pat/mailbox"/call
    (box/"archive").mkdir(parents=True)
    (box/"archive/OLD.b2f").write_bytes(b"Mid: OLD\r\nFrom: W1XYZ\r\nTo: K2ABC\r\nSubject: Initial\r\nBody: 4\r\n\r\ntest\r\n")
    return box


with tempfile.TemporaryDirectory() as td:
    root=Path(td)
    a,b=root/"a",root/"b"
    box=setup(a,"K2ABC"); remote=setup(b,"W1XYZ")
    peer=subprocess.Popen(["pat","--listen","telnet","http","--addr","127.0.0.1:18775"],env=dict(os.environ,HOME=str(b)))
    try:
        for _ in range(60):
            try:
                with socket.create_connection(("127.0.0.1",18775),.2):break
            except OSError:time.sleep(.1)
        else:raise RuntimeError("Pat listener did not start")
        artifact=root/"test.bin";artifact.write_bytes(bytes(range(256)))
        subprocess.run(["pat","compose","--attachment",str(artifact),"--p2p-only","--subject","Test","--","W1XYZ"],
                       input=b"Test exchange\n",env=dict(os.environ,HOME=str(a)),check=True)
        queued,=(box/"out").glob("*.b2f")
        exchange(a,"telnet://K2ABC@127.0.0.1:18774/W1XYZ?p2p=true")
        assert artifact.read_bytes() in (remote/"in"/queued.name).read_bytes()
        assert history(a)[0]["result"]=="Exchange complete" and history(a)[0]["sent"]==1
    finally:
        peer.terminate();peer.wait(timeout=8)
    fixture={"Gateways":[{"Callsign":"K2ABC-10","GatewayChannels":[{"ServiceCode":"MERCURY","SupportedModes":"VARA 500",
             "Frequency":10135500,"OperatingHours":"By arrangement"}]}]}
    rows=list(channels(fixture,"MERCURY"))
    (ledger(a)/"MERCURY.json").write_text(json.dumps({"rows":rows,"checked":100}))
    result=directory(a,{"search":"mercury"})
    assert result["total"]==1 and rows[0]["dial"]==10134000 and rows[0]["mode"]=="Mercury HF"
    assert not list(channels(fixture,"PUBLIC"))
    print("Pat Telnet exchanged a matching binary attachment; directory, service code, dial, and history verified.")
