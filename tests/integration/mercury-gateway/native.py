"""Two released ARM64 modems and a dummy CAT radio on a closed audio circuit."""
import array
import asyncio
import json
import math
import random
import os
from pathlib import Path
import signal
import socket
import tempfile
import time

from mercury_gateway import DEFAULT, Station
from mercury_gateway_chat import request as keyboard_request
from mercury_gateway_detector import sample_audio
from mercury_gateway_host import ini
from mercury_gateway_discovery import kiss_frame, station_frame, station_messages


async def wait_for(fn, deadline, label):
    while time.monotonic() < deadline:
        if result := fn():
            return result
        await asyncio.sleep(.5)
    raise RuntimeError("Timed out waiting for " + label)


async def trial():
    assert os.getuid() != 0 and not Path("/dev/snd").exists()
    assert {name for _, name in socket.if_nameindex()} == {"lo"}
    dir_ = Path(tempfile.mkdtemp())
    os.environ.update(HOME=str(dir_), XDG_RUNTIME_DIR=str(dir_), APP="mercurygw", RADIO="bench", GW_PTT="true")
    st = Station("bench")
    st.runtime.mkdir(parents=True)
    audio = Path("/run/dxberry/audio/bench/native")
    audio.parent.mkdir(parents=True)
    os.environ["PULSE_SERVER"] = "unix:" + str(audio)
    processes = []

    async def spawn(*args, env=None):
        process = await asyncio.create_subprocess_exec(*map(str, args), env=env, stdout=asyncio.subprocess.DEVNULL)
        processes.append(process)
        return process
    try:
        pulse = dir_ / "pulse.pa"
        pulse.write_text(f"load-module module-native-protocol-unix socket={audio} auth-anonymous=1\n"
            "load-module module-null-sink sink_name=BENCH rate=48000\n"
            "load-module module-null-sink sink_name=PEER rate=48000\n"
            "load-module module-remap-source source_name=BENCH.in master=PEER.monitor\n")
        await spawn("pulseaudio", "-n", "--daemonize=no", "--exit-idle-time=-1", "--file=" + str(pulse))
        await wait_for(audio.exists, time.monotonic() + 15, "PulseAudio")
        backend = await spawn("rigctld", "-m", "1", "-P", "RIG", "-T", "127.0.0.1", "-t", "4562")
        await spawn("python3", "/opt/dxberry/lib/mercury_gateway.py", "bridge", "bench",
                    env=dict(os.environ, RIGCTLD="127.0.0.1:4562"))
        profile = dict(DEFAULT, callsign="W1XYZ", grid="FN31", frequency=10135000, answer=True,
                       bandwidth=2300, busy_threshold_db=18, bulletin="Bench bulletin ENDTOEND")
        profile = st.save(profile, False, True)
        worker = await spawn("python3", "/opt/dxberry/lib/mercury_gateway.py", "serve", "bench")
        def state(): return st.report()["live"]["state"]
        await wait_for(lambda: state() == "Listening", time.monotonic() + 55, "native listener")
        print("Private gateway confirmed CAT frequency, mode, simplex, audio, and LISTEN ON.")

        def modem():
            children = Path(f"/proc/{worker.pid}/task/{worker.pid}/children").read_text().split()
            return next((int(p) for p in children if Path("/proc", p, "comm").exists()
                         and Path("/proc", p, "comm").read_text().strip() == "mercury"), None)
        old = modem()
        assert old
        os.kill(old, signal.SIGKILL)
        await wait_for(lambda: modem() not in (None, old) and state() == "Listening", time.monotonic() + 50, "crash recovery")
        print("Native modem recovered after SIGKILL.")
        backend.kill()
        await backend.wait()
        await wait_for(lambda: modem() is None, time.monotonic() + 30, "inhibit on CAT loss")
        await spawn("rigctld", "-m", "1", "-P", "RIG", "-T", "127.0.0.1", "-t", "4562")
        await wait_for(lambda: modem() and state() == "Listening", time.monotonic() + 50, "CAT reconnection")
        print("Gateway stopped on CAT loss, verified the dial, and reopened after reconnection.")
        # Feed only the closed peer sink. Establish broadband noise before adding
        # a carrier, then require the native detector to see the carrier go away.
        rng = random.Random(12)
        def waveform(seconds, tone=0):
            return array.array("h", (rng.randint(-1500,1500) + round(tone*math.sin(2*math.pi*1500*i/8000))
                                     for i in range(8000*seconds))).tobytes()
        player = await asyncio.create_subprocess_exec("pacat","--playback","--raw","--channels=1","--rate=8000",
            "--format=s16le","--device=PEER","--latency-msec=100", stdin=asyncio.subprocess.PIPE)
        processes.append(player)
        os.environ["GW_OWNER"] = "mercurygw"
        feed = asyncio.create_task(player.communicate(waveform(8) + waveform(12,14000) + waveform(12)))
        def edge(verdict):
            v = st.report()["live"]
            e = v.get("detector_edge") or {}
            return e if v.get("busy") == (verdict == "BUSY") and e.get("verdict") == verdict else None
        def measured(above):
            v = st.report()["live"]
            m = v.get("meter") or {}
            if m.get("excess_db") is not None and (m["excess_db"] >= profile["busy_threshold_db"]) == above:
                return m
        quiet = await wait_for(lambda: measured(False),time.monotonic()+8,"live quiet-channel reading")
        assert quiet["floor_db"] < 100 and quiet["history"]
        busy = await wait_for(lambda: edge("BUSY"), time.monotonic()+18, "native busy transition")
        assert abs(busy["peak_hz"]-1500) < 180 and busy["bands_over"] > 0, busy
        loud = await wait_for(lambda: measured(True),time.monotonic()+5,"live level above busy threshold")
        assert abs(loud["peak_hz"]-1500) < 180 and loud["excess_db"] > quiet["excess_db"]+6
        audio_check = await asyncio.to_thread(sample_audio,st)
        assert audio_check["clipped"] == 0 and audio_check["samples"] == 16000 and audio_check["peak_dbfs"] > -50
        await wait_for(lambda: edge("CLEAR"), time.monotonic()+17, "native clear transition")
        await wait_for(lambda: measured(False),time.monotonic()+6,"live level below threshold after carrier")
        await asyncio.wait_for(feed, 18)
        assert player.returncode == 0
        print("Native busy and clear measurements and independent receive-only audio check verified.")
        peer_ini = dir_ / "peer.ini"
        peer_ini.write_text(ini(dict(profile, callsign="K2ABC", answer=False)).replace("8300", "8400") +
                            "\n")
        peer = await spawn("mercury", "-C", peer_ini, "-p", "8400", "-b", "8110",
                           env=dict(os.environ, PULSE_SOURCE="BENCH.monitor", PULSE_SINK="PEER"))
        if os.getenv("MERCURY_MAIL_TRIAL"):
            from mail import exchange
            await exchange(st, dir_, spawn, wait_for, modem)
            return
        for _ in range(60):
            try:
                rd, ctrl = await asyncio.open_connection("127.0.0.1", 8400)
                break
            except ConnectionRefusedError:
                await asyncio.sleep(.5)
        else:
            raise ValueError("Peer did not open its TNC port")
        data, tx = await asyncio.open_connection("127.0.0.1", 8401)

        async def until(prefix):
            while True:
                line = (await rd.readuntil(b"\r")).decode().strip()
                if line.startswith(prefix):
                    return line
                if line == "WRONG":
                    raise ValueError("Peer refused TNC command")
        for cmd in ("MYCALL K2ABC", "BW2300"):
            ctrl.write((cmd + "\r").encode())
            await asyncio.wait_for(until("OK"), 10)
        peer_rx, peer_tx = await asyncio.open_connection("127.0.0.1", 8110)
        if os.getenv("MERCURY_FILE_TRIAL"):
            from files import exchange as file_exchange
            await file_exchange(st,rd,ctrl,data,tx,peer_rx,peer_tx,until,wait_for)
            return
        peer_profile = dict(profile, callsign="K2ABC", frequency=10141000, grid="FN42")
        peer_tx.write(kiss_frame(station_frame(peer_profile)))
        await peer_tx.drain()
        await wait_for(lambda: st.report()["announcements"], time.monotonic() + 55, "raw gateway announcement")
        heard = st.report()["announcements"][0]
        assert heard["call"] == "K2ABC" and heard["advertised_hz"] == 10141000 and heard["received_hz"] == 10135000
        print("Decoded upstream layout 2 over native DATAC16, including independent advertised dial.")
        ctrl.write(b"CONNECT K2ABC W1XYZ\r")
        await asyncio.wait_for(until("CONNECTED "), 160)
        print("Incoming call automatically accepted across the audio circuit.")
        await asyncio.wait_for(data.readuntil(b"HELP.\r"), 170)
        tx.write(b"INFO\r")
        await tx.drain()
        await asyncio.wait_for(data.readuntil(b"ENDTOEND\r"), 200)
        print("Remote caller read INFO from the public bulletin via native ARQ.")

        async def keyboard(action, **args):
            live = st.report()["live"]
            payload = dict(visit=live["visit"], session=live["keyboard"]["session"], action=action, **args)
            return await asyncio.to_thread(keyboard_request, st, json.dumps(payload).encode())

        same_modem = modem()
        await keyboard("join")
        await asyncio.wait_for(data.readuntil(b"joined the keyboard.\r"), 120)
        tx.write(b"hello from the remote keyboard\n")
        await tx.drain()
        await wait_for(lambda: ["rx","hello from the remote keyboard"] in st.report()["live"]["keyboard"]["lines"],
                       time.monotonic()+120, "inbound keyboard text")
        await keyboard("send", body="hello from the operator", id="1"*32)
        await asyncio.wait_for(data.readuntil(b"hello from the operator\n"), 120)
        assert modem() == same_modem
        print("Operator joined a live bulletin-board contact and exchanged native keyboard text.")

        ctrl.write(b"DISCONNECT\r")
        await asyncio.wait_for(until("DISCONNECTED"), 80)
        await wait_for(lambda: st.report()["history"][0]["result"] == "Disconnected", time.monotonic() + 55, "gateway history")
        row = st.report()["history"][0]
        assert row["peer"] == "K2ABC" and row["stats"]["rx_bytes"] >= 5 and row["stats"]["tx_bytes"] >= 12
        assert row["stats"].get("modulation") and row["stats"].get("bps") is not None
        assert row["stats"]["announcement"]["id"] == heard["id"] and row["stats"]["duration_s"] > 0
        assert row["stats"]["host_bps"] > 0
        ctrl.write(b"LISTEN ON\r")
        await ctrl.drain()
        await asyncio.wait_for(until("OK"), 10)
        await wait_for(lambda: state() == "Listening" and not st.report()["live"]["keyboard"]["unavailable"],
                       time.monotonic()+65, "idle home channel")
        await keyboard("call", peer="K2ABC")
        await asyncio.wait_for(until("CONNECTED "), 150)
        await wait_for(lambda: state()=="Keyboard connected", time.monotonic()+25, "outgoing connected")
        await keyboard("send", body="outgoing test", id="2"*32)
        await asyncio.wait_for(data.readuntil(b"outgoing test\n"), 120)
        await keyboard("end")
        await asyncio.wait_for(until("DISCONNECTED"), 100)
        await wait_for(lambda: state()=="Listening", time.monotonic()+60, "listening after keyboard")
        assert modem() == same_modem
        print("Outgoing call, text and return to listening used the same Mercury process.")
        profile.update(scan=True, calling=[10140000], visit_interval=30, dwell=25, jitter=0, announcements="manual")
        profile = st.save(profile, False, True)
        await wait_for(lambda: st.report()["live"].get("can_announce"), time.monotonic() + 90, "manual discovery visit")
        assert st.report()["live"]["dial"] == 10140000
        assert not any(e["kind"] == "announcement_key_authorized" for e in st.report()["diagnostics"])
        req = await asyncio.create_subprocess_exec("python3", "/opt/dxberry/lib/mercury_gateway.py", "announce", "bench",
            env=dict(os.environ, GW_OWNER="mercurygw"), stdout=asyncio.subprocess.DEVNULL)
        assert await req.wait() == 0
        frame = await asyncio.wait_for(anext(station_messages(peer_rx)), 25)
        assert frame == ("W1XYZ", 10135000, "FN31", 2300), frame
        await wait_for(lambda: state() == "Listening" and st.report()["live"].get("dial") == 10135000, time.monotonic() + 60, "home dial")
        assert any(e["kind"] == "announcement_key_authorized" for e in st.report()["diagnostics"])
        print("Native visit, one operator-requested frame advertising the home dial, return and contact correlation verified.")
        ctrl.write(b"LISTEN ON\r")
        await ctrl.drain()
        await asyncio.wait_for(until("OK"), 5)
        profile.update(scan=False, announcements="off", probes=True)
        profile = st.save(profile, False, True)
        await wait_for(lambda: st.report()["live"].get("can_probe"), time.monotonic() + 40, "operator link test availability")
        probe = await asyncio.create_subprocess_exec("python3", "/opt/dxberry/lib/mercury_gateway.py", "probe", "bench",
            env=dict(os.environ, GW_OWNER="mercurygw"), stdin=asyncio.subprocess.PIPE)
        await probe.communicate(json.dumps({"id": heard["id"]}).encode())
        assert probe.returncode == 0
        await asyncio.wait_for(until("CONNECTED "), 100)
        tx.write(b"Bench station greeting\r")
        await tx.drain()
        await asyncio.wait_for(until("DISCONNECTED"), 100)

        def probe_result():
            return next((r for r in st.report()["history"] if r["stats"].get("direction") == "outbound test" and r["end"]), None)
        tested = await wait_for(probe_result, time.monotonic() + 45, "operator link test result")
        assert tested["stats"]["connected"] and tested["frequency"] == heard["advertised_hz"] and tested["stats"]["announcement"]["id"] == heard["id"]
        assert tested["stats"]["setup_s"] > 0 and tested["stats"]["host_bps"] > 0
        await wait_for(lambda: state() == "Listening" and st.report()["live"].get("dial") == 10135000, time.monotonic() + 75, "home after experiment")
        print("Operator-directed ARQ probe connected on the advertised dial and recorded measured setup and throughput.")
        profile.update(start="00:00", end="00:01", timezone="UTC")
        import datetime
        if datetime.datetime.now(datetime.timezone.utc).hour == 0:
            profile.update(start="02:00", end="02:01")
        st.save(profile, False, True)
        await wait_for(lambda: state() == "Outside operating schedule" and modem() is None, time.monotonic() + 25, "scheduled close")
        print("Connection history, host byte counts, modulation and scheduled close verified.")
    finally:
        if st.live.exists():
            print("Last gateway report:", st.live.read_text(), st.report()["diagnostics"][:10])
        for p in reversed(processes):
            if p.returncode is None:
                p.terminate()
        for p in processes:
            try:
                await asyncio.wait_for(p.wait(), 5)
            except TimeoutError:
                p.kill()
                await p.wait()

asyncio.run(trial())
