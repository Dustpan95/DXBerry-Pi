import importlib.machinery
import importlib.util
import os
from pathlib import Path
import plistlib
import ssl
import subprocess
import tempfile
from unittest.mock import patch

loader = importlib.machinery.SourceFileLoader("station_trust", "provision/lib/station-trust.py")
spec = importlib.util.spec_from_loader(loader.name, loader)
trust = importlib.util.module_from_spec(spec)
loader.exec_module(trust)

with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    trust.TLS = base / "tls"
    trust.TLS.mkdir()
    trust.KEY, trust.CERT = trust.TLS / "station.key", trust.TLS / "station.crt"
    trust.CA, trust.PUBLIC = trust.TLS / "local-ca", base / "public"
    trust.openssl("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                  "-nodes", "-subj", "/CN=dxberry", "-keyout", trust.KEY, "-out", trust.CERT,
                  "-addext", "basicConstraints=critical,CA:FALSE")
    original_key = trust.KEY.read_bytes()
    for name in ("nginx", "systemctl"):
        stub = base / name
        stub.write_text("#!/bin/sh\nexit 0\n")
        stub.chmod(0o755)
    os.environ["PATH"] = tmp + ":" + os.environ["PATH"]
    def apply(ip, enroll=False):
        with tempfile.TemporaryDirectory(dir=trust.TLS) as work, patch.object(
                trust, "identities", return_value=("fixture", ["fixture.local"], [ip])):
            trust.update(Path(work), enroll)
    os.umask(0o077)
    apply("192.0.2.1", True)
    root = trust.PUBLIC / "station-ca.crt"
    profile = plistlib.loads((trust.PUBLIC / "station-ca.mobileconfig").read_bytes())
    assert profile["PayloadContent"][0]["PayloadContent"] == ssl.PEM_cert_to_DER_cert(root.read_text())
    original_root, original_leaf = root.read_bytes(), trust.CERT.read_bytes()
    apply("192.0.2.1")
    assert trust.CERT.read_bytes() == original_leaf
    apply("192.0.2.2")
    assert root.read_bytes() == original_root and trust.CERT.read_bytes() != original_leaf
    assert trust.KEY.read_bytes() == original_key and (trust.CA / "root.key").stat().st_mode & 0o077 == 0
    trust.openssl("verify", "-verify_ip", "192.0.2.2", "-CAfile", root, trust.CERT)
    trust.openssl("verify", "-verify_hostname", "fixture.local", "-CAfile", root, trust.CERT)
    trust.openssl("req", "-x509", "-key", trust.KEY, "-subj", "/CN=operator", "-out", trust.CERT)
    custom = trust.CERT.read_bytes()
    try:
        apply("192.0.2.2")
    except ValueError:
        pass
    else:
        raise AssertionError("replaced operator certificate")
    assert trust.CERT.read_bytes() == custom
