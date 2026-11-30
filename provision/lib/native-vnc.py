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
APPS = Path("/opt/dxberry/lib/apps")
GENERATOR = Path("/etc/systemd/system-generators/dxberry-native-vnc")
GENERATOR_SOURCE = Path("/opt/dxberry/bin/dxberry-vnc-generator")
PROGRAM = r"[a-z][a-z0-9_]{0,15}"
RADIO = r"[a-z][a-z0-9]{0,11}"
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


def settings(args, max_port):
    if not Path(SERVER).exists():
        raise ValueError("Install tigervnc-scraping-server first.")
    account = operator(args.login)
    address = lan(args.interface)
    if not 1024 <= args.port <= max_port:
        raise ValueError(f"Choose a port from 1024 to {max_port}.")
    # A stable identity per operator lets the viewer recognize the station after reboot.
    key = CONFIG / f"host-{account.pw_uid}.pem"
    if not key.exists():
        atomic(key, subprocess.check_output(["openssl", "genrsa", "-traditional", "3072"]), 0o600)
    return {"interface": args.interface, "network": str(address.network), "login": args.login, "port": args.port}


def configure(args, unit, parent):
    config = settings(args, 65535)
    dest = CONFIG / (args.session + ".json")
    atomic(dest, json.dumps(config).encode(), 0o600)
    subprocess.run(["systemctl", "link", str(TEMPLATE)], check=True)
    dropin = Path("/etc/systemd/system") / (unit + ".d")
    dropin.mkdir(exist_ok=True)
    atomic(dropin / "10-lan.conf", f"[Service]\nIPAddressDeny=any\nIPAddressAllow={config['network']}\n".encode(), 0o644)
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "enable", unit], check=True)
    if subprocess.run(["systemctl", "is-active", "--quiet", parent]).returncode == 0:
        subprocess.run(["systemctl", "restart", unit], check=True)


def radio_file(radio):
    return CONFIG / "radios" / (radio + ".json")


def excluded(session):
    return CONFIG / "excluded" / session


def inherits(session):
    return not (CONFIG / (session + ".json")).exists() and not excluded(session).exists()


def generate(output):
    """systemd reruns generators at boot and daemon-reload, including station upgrades."""
    for rule in sorted((CONFIG / "radios").glob("*.json")):
        radio = rule.stem
        if not re.fullmatch(RADIO, radio):
            continue
        network = ipaddress.IPv4Network(json.loads(rule.read_text())["network"])
        if not any(network.subnet_of(private) for private in PRIVATE):
            raise ValueError(f"Invalid LAN subnet in {rule}")
        for module in sorted(APPS.glob("*.sh")):
            session = f"{module.stem}-{radio}"
            if not re.fullmatch(PROGRAM, module.stem) or not inherits(session):
                continue
            unit = f"dxberry-native-vnc@{session}.service"
            wants = output / f"dxberry-screen@{session}.service.wants"
            wants.mkdir(parents=True, exist_ok=True)
            (wants / unit).symlink_to(TEMPLATE)
            dropin = output / (unit + ".d")
            dropin.mkdir(exist_ok=True)
            (dropin / "20-radio.conf").write_text(
                f"[Unit]\nConditionPathExists=\nConditionPathExists={rule}\n"
                f"[Service]\nIPAddressDeny=any\nIPAddressAllow={network}\n"
                f"Environment=DXB_VNC_INHERITED_NETWORK={network}\n"
                f"ExecCondition=/opt/dxberry/bin/dxberry-vnc desktop %i\n")


def desktop(session):
    envfile = RUN / "sessions" / (session + ".env")
    if not envfile.is_file():
        return {}
    return dict(line.split("=", 1) for line in envfile.read_text().splitlines() if "=" in line)


def configure_radio(args):
    radio = args.session
    rule = radio_file(radio)
    enable = args.action == "enable-radio"
    changed = False
    if enable:
        config = settings(args, 65534)  # reserve the next port for a companion desktop
        changed = not rule.exists() or json.loads(rule.read_text()) != config
        GENERATOR.parent.mkdir(parents=True, exist_ok=True)
        if not GENERATOR.is_symlink():
            GENERATOR.symlink_to(GENERATOR_SOURCE)
        if GENERATOR.resolve() != GENERATOR_SOURCE:
            raise ValueError("A different systemd generator already uses this name.")
        subprocess.run(["systemctl", "link", str(TEMPLATE)], check=True)
        rule.parent.mkdir(mode=0o700, exist_ok=True)
        atomic(rule, json.dumps(config).encode(), 0o600)
    else:
        rule.unlink(missing_ok=True)
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    # Dependencies take effect on the next session start. Reconcile desktops
    # already running without restarting the operator's program.
    units = subprocess.check_output(["systemctl", "list-units", "--plain", "--no-legend",
                                     "--state=active,activating", f"dxberry-screen@*-{radio}.service"], text=True)
    for line in units.splitlines():
        match = re.fullmatch(rf"dxberry-screen@({PROGRAM}-{radio})\.service", line.split()[0])
        if match and inherits(match[1]) and desktop(match[1]).get("SCREEN") == "yes":
            verb = ("restart" if changed else "start") if enable else "stop"
            subprocess.run(["systemctl", verb, f"dxberry-native-vnc@{match[1]}.service"], check=True)


def memory_file(label, data, uid):
    fd = os.memfd_create(label)
    os.write(fd, data)
    os.lseek(fd, 0, os.SEEK_SET)
    os.fchown(fd, uid, -1)
    os.fchmod(fd, 0o400)
    os.set_inheritable(fd, True)
    return f"/proc/self/fd/{fd}"


def viewer_settings(session, display):
    path = CONFIG / (session + ".json")
    if path.is_file():
        return json.loads(path.read_text())
    config = json.loads(radio_file(session.split("-")[1]).read_text())
    if excluded(session).exists() or os.environ.get("DXB_VNC_INHERITED_NETWORK") != config["network"]:
        raise ValueError("Radio-wide LAN sharing is not active for this session.")
    # The screen manager allocates an even display to the owning program
    # and the adjacent odd display to the parallel rig-control desktop.
    config["port"] += int(display) % 2
    return config


def serve(session):
    meta = desktop(session)
    display = meta.get("DISPLAY_NUM", "")
    if meta.get("SCREEN") != "yes" or not re.fullmatch(r"[0-9]{1,5}", display):
        raise ValueError("This program has no X desktop.")
    config = viewer_settings(session, display)
    account = operator(config["login"])
    address = lan(config["interface"])
    runtime = Path(os.environ["RUNTIME_DIRECTORY"])
    if str(address.network) != config["network"]:
        raise ValueError("LAN subnet changed. Enable the viewer again for this subnet.")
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
    generator = commands.add_parser("generate", help=argparse.SUPPRESS)
    generator.add_argument("output", type=Path)
    for action in ("enable", "disable", "serve", "desktop", "enable-radio", "disable-radio"):
        command = commands.add_parser(action)
        command.add_argument("session", metavar="RADIO" if action.endswith("-radio") else "PROGRAM-RADIO")
        if action.startswith("enable"):
            command.add_argument("interface")
            command.add_argument("login")
            command.add_argument("--port", type=int, default=5900)
    args = p.parse_args()
    if os.geteuid() != 0:
        p.error("Run as root.")
    if args.action == "generate":
        generate(args.output)
        return
    pattern = RADIO if args.action.endswith("-radio") else f"{PROGRAM}-{RADIO}"
    if not re.fullmatch(pattern, args.session):
        p.error("Run as root and specify a valid program session.")
    unit = f"dxberry-native-vnc@{args.session}.service"
    parent = f"dxberry-screen@{args.session}.service"
    if args.action == "desktop":
        sys.exit(0 if desktop(args.session).get("SCREEN") == "yes" else 1)
    if args.action == "serve":
        serve(args.session)
        return
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (CONFIG / "setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action.endswith("-radio"):
            configure_radio(args)
        elif args.action == "enable":
            configure(args, unit, parent)
            excluded(args.session).unlink(missing_ok=True)
        else:
            if radio_file(args.session.split("-")[1]).exists():
                exception = excluded(args.session)
                exception.parent.mkdir(mode=0o700, exist_ok=True)
                atomic(exception, b"", 0o600)
            subprocess.run(["systemctl", "stop", unit], check=True)
            if (CONFIG / (args.session + ".json")).exists():
                subprocess.run(["systemctl", "disable", unit], check=True)
            (CONFIG / (args.session + ".json")).unlink(missing_ok=True)
            (Path("/etc/systemd/system") / (unit + ".d") / "10-lan.conf").unlink(missing_ok=True)
            subprocess.run(["systemctl", "daemon-reload"], check=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
