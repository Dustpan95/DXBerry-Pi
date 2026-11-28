"""Opt-in LAN viewer for an existing program desktop. Invoked by dxberry-vnc."""
import argparse
import fcntl
import grp
import ipaddress
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys
import tempfile
import time

CONFIG = Path("/etc/dxberry/native-vnc")
RUN = Path("/run/dxberry")
UNIT = "dxberry-native-vnc@.service"
TEMPLATE = Path("/opt/dxberry/templates") / UNIT
SERVER = "/usr/bin/X0tigervnc"
PRIVATE = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def atomic(path, data, mode):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        try:
            out.write(data)
            out.flush()
            os.fchmod(out.fileno(), mode)
            os.replace(out.name, path)
        finally:
            Path(out.name).unlink(missing_ok=True)


def operator(name):
    account = pwd.getpwnam(name)
    if account.pw_uid == 0 or grp.getgrnam("dxbscreen").gr_gid not in os.getgrouplist(name, account.pw_gid):
        raise ValueError("Choose a non-root station account in dxbscreen.")
    return account


def lan(interface):
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,15}", interface) or not Path("/sys/class/net", interface, "device").exists():
        raise ValueError("Choose the station's physical Ethernet or Wi-Fi interface.")
    data = subprocess.check_output(["ip", "-j", "-4", "addr", "show", "dev", interface])
    for item in json.loads(data)[0]["addr_info"]:
        address = ipaddress.IPv4Interface(f"{item['local']}/{item['prefixlen']}")
        if item["scope"] == "global" and any(address.network.subnet_of(net) for net in PRIVATE):
            return address
    raise ValueError("The interface needs an on-link private IPv4 address.")


def configure(args, unit, parent):
    if not Path(SERVER).exists():
        raise ValueError("Install tigervnc-scraping-server first.")
    account = operator(args.login)
    address = lan(args.interface)
    if not 1024 <= args.port <= 65535:
        raise ValueError("Choose a port from 1024 to 65535.")
    # A stable identity per operator lets the viewer recognize the station after reboot.
    key = CONFIG / f"host-{account.pw_uid}.pem"
    if not key.exists():
        atomic(key, subprocess.check_output(["openssl", "genrsa", "-traditional", "3072"]), 0o600)
    config = {"interface": args.interface, "network": str(address.network), "login": args.login, "port": args.port}
    dest = CONFIG / (args.session + ".json")
    atomic(dest, json.dumps(config).encode(), 0o600)
    subprocess.run(["systemctl", "link", str(TEMPLATE)], check=True)
    dropin = Path("/etc/systemd/system") / (unit + ".d")
    dropin.mkdir(exist_ok=True)
    atomic(dropin / "10-lan.conf", f"[Service]\nIPAddressDeny=any\nIPAddressAllow={address.network}\n".encode(), 0o644)
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "enable", unit], check=True)
    if subprocess.run(["systemctl", "is-active", "--quiet", parent]).returncode == 0:
        subprocess.run(["systemctl", "restart", unit], check=True)


def memory_file(label, data, uid):
    fd = os.memfd_create(label)
    os.write(fd, data)
    os.lseek(fd, 0, os.SEEK_SET)
    os.fchown(fd, uid, -1)
    os.fchmod(fd, 0o400)
    os.set_inheritable(fd, True)
    return f"/proc/self/fd/{fd}"


def serve(session):
    config = json.loads((CONFIG / (session + ".json")).read_text())
    account = operator(config["login"])
    address = lan(config["interface"])
    runtime = Path(os.environ["RUNTIME_DIRECTORY"])
    if str(address.network) != config["network"]:
        raise ValueError("LAN subnet changed. Enable the viewer again for this subnet.")
    envfile = RUN / "sessions" / (session + ".env")
    meta = dict(line.split("=", 1) for line in envfile.read_text().splitlines())
    display = meta["DISPLAY_NUM"]
    if meta["SCREEN"] != "yes" or not re.fullmatch(r"[0-9]{1,5}", display):
        raise ValueError("This program has no X desktop.")
    apps = pwd.getpwnam("dxbapps")
    auth = RUN / "sessions" / (session + ".d") / "Xauthority"
    for _ in range(100):
        if (RUN / "screens" / (session + ".sock")).is_socket():
            break
        time.sleep(0.1)
    else:
        raise ValueError("The program desktop is unavailable.")
    # Read this app-owned file with the app's permissions, even if it is a symlink.
    cookie = subprocess.check_output(["/usr/bin/head", "-c", "8193", auth], user=apps.pw_uid,
                                     group=apps.pw_gid, extra_groups=[grp.getgrnam("dxbscreen").gr_gid], timeout=3)
    if not 0 < len(cookie) <= 8192:
        raise ValueError("Invalid desktop authorization file.")
    xauth = memory_file("xauth", cookie, account.pw_uid)
    key = memory_file("vnc-key", (CONFIG / f"host-{account.pw_uid}.pem").read_bytes(), account.pw_uid)
    # Bind authentication and the advertised address to this one session.
    atomic(runtime / "endpoint", f"{address.ip}:{config['port']}\n".encode(), 0o644)
    os.setgroups([])
    os.setgid(account.pw_gid)
    os.setuid(account.pw_uid)
    os.execve(SERVER, [SERVER, "-display", ":" + display, "-interface", str(address.ip),
                       "-rfbport", str(config["port"]), "-UseIPv6=0",
                       "-SecurityTypes", "RA2_256,RA2", "-RequireUsername=1", "-RSAKey", key,
                       "-PlainUsers", account.pw_name, "-PAMService", "tigervnc", "-AlwaysShared=1",
                       "-AcceptSetDesktopSize=0", "-UseSHM=0", "-desktop", session],
              {"PATH": "/usr/bin:/bin", "XAUTHORITY": xauth, "HOME": account.pw_dir,
               "USER": account.pw_name, "LOGNAME": account.pw_name})


def main():
    p = argparse.ArgumentParser(prog="dxberry-vnc", description="Share a program window with RealVNC Viewer on the LAN.")
    commands = p.add_subparsers(dest="action", required=True)
    for action in ("enable", "disable", "serve"):
        command = commands.add_parser(action)
        command.add_argument("session", metavar="PROGRAM-RADIO")
        if action == "enable":
            command.add_argument("interface")
            command.add_argument("login")
            command.add_argument("--port", type=int, default=5900)
    args = p.parse_args()
    if os.geteuid() != 0 or not re.fullmatch(r"[a-z][a-z0-9_]{0,15}-[a-z][a-z0-9]{0,11}", args.session):
        p.error("Run as root and specify a valid program session.")
    unit = f"dxberry-native-vnc@{args.session}.service"
    parent = f"dxberry-screen@{args.session}.service"
    if args.action == "serve":
        serve(args.session)
        return
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (CONFIG / "setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == "enable":
            configure(args, unit, parent)
        else:
            subprocess.run(["systemctl", "disable", "--now", unit], check=True)
            (CONFIG / (args.session + ".json")).unlink(missing_ok=True)
            (Path("/etc/systemd/system") / (unit + ".d") / "10-lan.conf").unlink(missing_ok=True)
            subprocess.run(["systemctl", "daemon-reload"], check=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
