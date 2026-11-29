#!/usr/bin/python3
"""Enroll this station in local HTTPS trust and renew its server certificate."""
import fcntl
import hashlib
import ipaddress
import os
import plistlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

TLS = Path("/etc/dxberry/tls")
CA = TLS / "local-ca"
CERT = TLS / "station.crt"
KEY = TLS / "station.key"
PUBLIC = Path("/var/lib/dxberry-public")
UNITS = Path("/opt/dxberry/templates")


def openssl(*args, data=None):
    return subprocess.run(["openssl", *args], input=data, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=True).stdout


def valid(*args):
    return subprocess.run(["openssl", *args], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def publish(path, content, mode):
    if path.exists() and path.read_bytes() == content:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(content)
            tmp.flush()
            os.fchmod(tmp.fileno(), mode)
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def identities():
    host = socket.gethostname().lower().rstrip(".")
    if len(host) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                                  for label in host.split(".")):
        raise ValueError("Configure a valid station hostname before enrollment.")
    dns = {host, "dxberry.local"}
    if "." not in host:
        dns.add(host + ".local")
    addresses = subprocess.check_output(["hostname", "-I"], text=True)
    ips = {str(ip) for word in addresses.split() if (ip := ipaddress.ip_address(word))
           and not ip.is_loopback and not ip.is_link_local}
    return host, sorted(dns), sorted(ips)


def create_authority(work, host):
    # Only migrate the stock DXBerry leaf. An operator's own certificate takes precedence.
    names = openssl("x509", "-in", CERT, "-noout", "-subject", "-issuer", "-nameopt", "RFC2253").splitlines()
    if names != [b"subject=CN=dxberry", b"issuer=CN=dxberry"] or not valid(
            "verify", "-no_check_time", "-check_ss_sig", "-CAfile", CERT, CERT):
        raise ValueError("An operator-managed certificate is installed. It was left in place.")
    new = work / "authority"
    new.mkdir(mode=0o700)
    openssl("req", "-x509", "-newkey", "rsa:3072", "-nodes", "-sha256", "-days", "3650",
            "-subj", "/CN=DXBerry Local CA " + host[:48], "-keyout", new / "root.key", "-out", new / "root.crt",
            "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    shutil.copyfile(CERT, new / "original-station.crt")
    new.rename(CA)


def update(work, enrolling):
    host, dns, ips = identities()
    if openssl("x509", "-in", CERT, "-noout", "-pubkey") != openssl("pkey", "-in", KEY, "-pubout"):
        raise ValueError("The station certificate and key do not match.")
    if not CA.exists():
        if not enrolling:
            raise ValueError("Local trust has not been enabled.")
        create_authority(work, host)
    root = CA / "root.crt"
    pending = CA / "reload-pending"
    names = ",".join(["DNS:" + x for x in dns] + ["IP:" + x for x in ips])
    managed = valid("verify", "-no_check_time", "-CAfile", root, CERT)
    if not managed and CERT.read_bytes() != (CA / "original-station.crt").read_bytes():
        raise ValueError("The station certificate was replaced outside local trust. Renewal stopped.")
    san_file = CA / "issued-names"
    if not (managed and san_file.exists() and san_file.read_text() == names
            and valid("x509", "-checkend", str(30 * 86400), "-noout", "-in", CERT)):
        if not valid("x509", "-checkend", str(181 * 86400), "-noout", "-in", root):
            raise ValueError("The local authority is nearing expiry. Plan a new device enrollment.")
        ext = work / "extensions"
        ext.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                       "extendedKeyUsage=serverAuth\nsubjectAltName=" + names + "\n")
        csr = openssl("req", "-new", "-key", KEY, "-subj", "/CN=" + host[:64])
        leaf = work / "leaf.crt"
        openssl("x509", "-req", "-sha256", "-days", "180", "-CA", root, "-CAkey", CA / "root.key",
                "-set_serial", "0x" + os.urandom(16).hex(), "-extfile", ext, "-out", leaf, data=csr)
        openssl("verify", "-purpose", "sslserver", "-CAfile", root, leaf)
        pending.touch(mode=0o600)
        publish(CERT, leaf.read_bytes(), 0o644)
        publish(san_file, names.encode(), 0o600)
    if pending.exists():
        subprocess.run(["nginx", "-t"], check=True)
        subprocess.run(["systemctl", "reload", "nginx"], check=True)
        pending.unlink()
    der = openssl("x509", "-in", root, "-outform", "DER")
    fingerprint = hashlib.sha256(der).hexdigest().upper()
    identity = "org.dxberry.station." + fingerprint.lower()
    def payload(kind, suffix):
        return dict(PayloadType=kind, PayloadVersion=1, PayloadIdentifier=identity + suffix,
                    PayloadUUID=str(uuid.uuid5(uuid.NAMESPACE_DNS, identity + suffix)).upper(),
                    PayloadDisplayName="DXBerry Local CA (" + host + ")")
    profile = payload("Configuration", ".profile")
    profile["PayloadContent"] = [dict(payload("com.apple.security.root", ".ca"), PayloadContent=der)]
    PUBLIC.mkdir(exist_ok=True)
    PUBLIC.chmod(0o755)
    publish(PUBLIC / "station-ca.mobileconfig", plistlib.dumps(profile), 0o644)
    publish(PUBLIC / "station-ca.crt", root.read_bytes(), 0o644)
    print("Root certificate SHA-256:", fingerprint)


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("enable", "renew"):
        sys.exit("Usage: dxberry-trust enable|renew")
    if os.geteuid() != 0:
        sys.exit("Run as root on the station.")
    os.umask(0o077)
    with (TLS / ".trust.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(dir=TLS) as tmp:
            update(Path(tmp), sys.argv[1] == "enable")
        if sys.argv[1] == "enable":
            for suffix in ("service", "timer"):
                subprocess.run(["systemctl", "link", str(UNITS / ("dxberry-trust-renew." + suffix))], check=True)
            subprocess.run(["systemctl", "daemon-reload"], check=True)
            subprocess.run(["systemctl", "enable", "--now", "dxberry-trust-renew.timer"], check=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
