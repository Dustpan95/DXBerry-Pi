"""Per-radio CAT relay. Physically key only on the configured simplex channel."""
import asyncio
import contextlib
import json
import os
import time
import re

from mercury_gateway import in_schedule
from mercury_gateway_detector import operating_settings
from mercury_gateway_discovery import heard_station, note
from mercury_gateway_host import dial_ok, rig


def ptt_value(line):
    # Hamlib netrigctl uses both extended (+\\set_ptt) and short (T) syntax.
    tokens = line.decode("ascii").strip().lstrip("+;|,").split()
    if not tokens or tokens[0] not in ("T", "\\set_ptt", "set_ptt"):
        return None
    return tokens[-1] != "0"


async def relay(station, addr, reader, client):
    upstream = None
    tasks = []
    keyed = False

    async def requests():
        nonlocal keyed
        while raw := await reader.readline():
            announcement = None
            value = ptt_value(raw)
            if value:
                c = station.read()
                if not in_schedule(c) or os.getenv("GW_PTT") != "true":
                    raise ValueError("PTT is unavailable for this schedule or interface.")
                marker = station.runtime / "visit"
                if marker.exists():
                    visit = json.loads(marker.read_text())
                    dial = visit["dial"]
                    if visit.get("probe"):
                        permit = json.loads((station.runtime / "probe-ptt").read_text())
                        observation = heard_station(station, visit["probe"])
                        enabled = (c["probes"] and observation["advertised_hz"] == dial
                                   and permit["id"] == visit["probe"])
                    else:
                        path = station.runtime / "permit"
                        permit = json.loads(path.read_text())
                        path.unlink()  # one physical key-on per announcement
                        enabled = c["scan"] and c["announcements"] != "off" and dial in c["calling"]
                    same_profile = permit.get("revision") == c["revision"]
                    if visit.get("probe") and not same_profile:
                        same_profile = permit.get("operating_settings") == operating_settings(c)
                    if not (enabled and same_profile and permit.get("dial") == dial
                            and permit.get("visit") == visit["visit"] and await asyncio.to_thread(dial_ok, dict(c, frequency=dial, answer=True), addr)
                            and time.monotonic() < permit.get("expires", 0) and station.read() == c and in_schedule(c)):
                        raise ValueError("Discovery PTT permit expired or the channel changed.")
                    if not visit.get("probe"):
                        if (station.runtime / "inhibit").exists():
                            raise ValueError("Discovery channel activity invalidated the permit.")
                        announcement = (dial, c["frequency"])
                elif not c["answer"] or not await asyncio.to_thread(dial_ok, c, addr):
                    raise ValueError("Refused PTT outside the confirmed service channel.")
                keyed = True
            upstream.write(raw)
            await upstream.drain()
            if announcement:
                note(station, "announcement_key_authorized", announcement[0], advertised_hz=announcement[1])
            # Keep the unkey fallback armed through socket close, including if
            # the peer dies between queuing the command and the radio reading it.

    async def responses(source):
        while data := await source.read(4096):
            client.write(data)
            await client.drain()

    try:
        source, upstream = await asyncio.wait_for(asyncio.open_connection(*addr), 3)
        tasks = [asyncio.create_task(requests()), asyncio.create_task(responses(source))]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except (OSError, ValueError, asyncio.TimeoutError) as error:
        print("Radio relay:", error, flush=True)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if upstream:
            upstream.close()
        if keyed:
            with contextlib.suppress(OSError, ValueError):
                await asyncio.to_thread(rig, "T", "0", address=addr)
        client.close()


async def listen(station, addr):
    path = station.runtime / "cat"
    path.unlink(missing_ok=True)
    server = await asyncio.start_unix_server(lambda r, w: relay(station, addr, r, w), path, limit=4096)
    os.chmod(path, 0o600)
    async with server:
        await server.serve_forever()


def bridge(station):
    target = re.fullmatch(r"127\.0\.0\.1:([0-9]{1,5})", os.getenv("RIGCTLD", ""))
    if not target or not 1 <= int(target[1]) <= 65535 or os.getenv("APP") != "mercurygw" or os.getenv("RADIO") != station.radio:
        raise ValueError("The gateway requires its assigned radio's local CAT endpoint.")
    asyncio.run(listen(station, ("127.0.0.1", int(target[1]))))
