# Operating a DXBerry-Pi station

Open [**Menu → Help**](screenshots/operator-help.png) on the station for a searchable local copy of the operating instructions. Every catalog program has a topic. The guide is included in both the system image and the in-place update. Find a mode in **Programs**, open a running session on its named radio, or use **Radio and modem setup** to check dependencies and the current owner.

| First connection | Program search | Radio monitor |
| --- | --- | --- |
| ![Phone with the first radio setup steps](screenshots/setup-radio.png) | ![Program search, running gateway and setup links](screenshots/operator-programs.png) | ![Read-only CAT meters in the Winlink radio view](screenshots/operator-meters.png) |

These examples use simulated station readings. Actual meters depend on the transceiver and Hamlib driver.

## Set up the station once

1. On a newly flashed drive open `START-HERE.html` and save the generated `dxberry.txt` on the boot partition. The generated file uses DHCP, Ethernet and UTC. For other settings use the supplied example file. Enter your callsign to seed new program profiles. Coordinates are optional in the example and enable a position beacon. Connect Ethernet for first boot. The boot partition's `dxberry-status.txt` records which setup steps completed.
2. Sign in to the HTTPS station console as `dietpi`. Register each interface under **Station → Radios**. Give each radio a recognizable label. A transceiver with built-in USB audio may expose both CAT and audio on one cable. A separate sound interface needs its own audio pin. An audio-only APRS radio can use **None** for CAT.
3. Select the Hamlib model, baud rate and PTT method that match the radio. The model determines the controls and meters the radio can report. Use **None** for PTT when setting up a receiving station. On a radio with hardware VOX, turn VOX off at the transceiver for receive-only commissioning.
4. Choose **Full** wiring for DXBerry to configure the application. Choose **Names only** to retain a setup you manage in the application, including its mixer levels. Reconnect each interface to its registered USB port, or update its pin if you move it. Radios that share a hub port can keep separate profiles when their USB IDs or serial numbers distinguish them. Two identical serial-less interfaces need distinct ports for automatic identification. Use **Programs** to install the software and **Choose a program** on a free radio. Use **Switch program** to change an assignment.
5. Open the program and confirm the selected radio, input level and frequency. A quiet band can have good audio without any decoded packets. Compare the waterfall or input meter with the radio's own audio. A known signal or a second station is needed to confirm a decode over RF.

### Radio status while operating

Choose **Radio status** beside the dial, in a program viewer or under Modems. The same monitor is available in Winlink’s Radio section, Mercury Gateway, fldigi, FreeDV setup, HF relay, the station planner and automation. Use **Pop out** to keep a separate window beside another app. In Winlink, changing the selected radio closes its monitor. Opening a monitor neither starts a program nor takes control of the radio.

Frequency, mode, filter, signal, voltage, PA current and temperature depend on CAT support. Receive and transmit readings require a confirmed state. During TX compare measured watts with the requested power percentage. After TX, the previous burst’s highest observed samples remain labeled for up to 90 seconds in that window. Short bursts can fall between samples. A dial change, stale data or lost connection clears the history. A dash indicates an unknown or inapplicable value. Use the radio’s own instruments for safety decisions.

### Browser audio and program transmit

**Radios → Edit → Browser audio → Listen only** disables the browser microphone and browser PTT while keeping the digital program's playback path. This setting affects only the selected radio. Changing it reconnects that radio's shared sound server if it is running. **Listen and use push-to-talk** restores browser transmit where the profile supports it. WSJT-X, WSJT-Z, HF Packet and Pat/ARDOP open the sound device directly. The browser's shared audio is unavailable while those programs own it.

### APRS input on USB interfaces

Start with **Direct sound card**. If Graywolf reports capture overruns on a mono interface that supports 48 kHz, try **Radios → Edit → Graywolf APRS input → Buffered mono (48 kHz)**. DXBerry creates an ALSA capture device for that radio. Managed Graywolf channels use it automatically. On a channel you created in Graywolf, select `dxberry_aprs_<radio ID>` as the input there. Keep the radio's normal device as the output. Compare input errors and decoded frames under similar conditions. Switch a hand-configured channel back to its direct input before removing its buffered device.

## Choose a program

| Program | Where it opens and how to check it |
| --- | --- |
| Graywolf | Open its web interface on port 8080. Check the VHF channel, input activity, received frames and packet counters. One service can host multiple channels. |
| WSJT-X | Open the program screen on the assigned radio. Check the rig name, dial frequency, input meter and waterfall. WSPR is under **Mode**. |
| WSJT-Z | Open its own program screen. Check the input and rig first. Configure Auto Call, Auto CQ, schedules and optional radio power on the radio's automation page. Each radio has its own profile. |
| JS8Call | Open the program screen. Check the callsign, grid, audio and time synchronization before waiting for activity. Profiles are per radio. |
| fldigi | Open the program screen. Complete the upstream wizard if prompted. Select a mode such as CW, PSK or Olivia and check the waterfall. Each radio has its own configuration directory. |
| flrig | Choose **flrig** as the radio's rig control. Open its screen, select the transceiver and pinned CAT port, and compare the displayed frequency with the dial. It runs alongside the operating program. |
| QSSTV | Open the SSTV program screen and check the receive waterfall. One station instance uses the selected radio. |
| Pat (Winlink) | Use **Winlink Mail → Account**, queue a message, then choose **Send & receive**. Internet needs no radio. For radio, select the modem, save, start Pat and use **Open Pat to connect**. Mercury mail uses the gateway’s own exchange. [Modem choices](winlink-modems.md) |
| Wavelog | Open the local logbook on port 8082. Complete its first-use installer. Set the destination and station profile in the DXBerry logbook settings. An existing LAN or hosted Cloudlog/Wavelog is also supported. |
| Mercury HF | Open the modem and chat window. Check the selected radio's audio and CAT PTT. A second Mercury station is needed for an ARQ contact. One modem runs at a time. |
| Mercury HF Gateway | Configure the radio under Programs, then assign the headless gateway on the radio desk. Receive or answer incoming calls, run a public bulletin board, visit discovery frequencies, test a heard station and export field reports. [Gateway setup](mercury-gateway.md) |
| HF APRS / Packet | Open its packet window and look for **Listening**. Select a row for the full frame. **Modem log** shows startup and audio errors. The composer requires a transmit-capable profile. |
| VarAC | Install native VarAC and XARA HF in **Programs**. Select **Full** wiring and **Native XARA · use radio PTT** in the radio's VarAC modem setting. Switch that radio to VarAC and check its modem connection log. |
| XARA HF | Open the standalone monitor to observe its modem log. To make a VarAC contact, release the standalone monitor and switch the radio to VarAC, which starts its own XARA modem. |
| FreeDV | [Configure a separate headset or a monitor session](freedv.md). |
| FreeDATA | [Open the native modem and client together](freedata.md). |
| JS8Mail, HRRM, ARDOP Mesh Chat | [Monitor first, then choose a compatible relay partner](community-relays.md). |
| HF Relay Messenger | [Use the running packet TNC for relay messages](hf-relay.md). |
| Experimental HF modem desk | [Run a local rehearsal before choosing a compatible partner](experimental-hf-modems.md). |
| LinBPQ | [Open the local node and bulletin board](linbpq-station.md). |
| HF spectrum receiver, SatDump | [Choose a dedicated SDR or recorded input](receive-station.md). |

Program screens can also be opened in an external VNC viewer when LAN VNC is enabled. Pat, Wavelog and Graywolf have web interfaces. QSSTV, Pat, Mercury, HF Packet, VarAC and standalone XARA each support one assignment at a time.

## Keep settings and logs

Use **Updates → Check now** for the station, system software and program feeds. In-place upgrades keep station credentials, radio profiles, application settings and logs. A program update may restart a running session. Before replacing the boot drive, back up the station configuration, program home and logbooks, including the database and uploaded files if you host Wavelog.

WSJT-X, WSJT-Z and JS8Call forward logged contacts through the station bridge. Configure the **logbook URL** and station credentials in DXBerry. The logging application's UDP port and the web logbook's HTTP port serve different purposes. Check the recent contacts and upload queue after logging. For RF acceptance, have another station confirm reception or use a second receiver into a suitable test setup.

[Installation, updates and LAN certificate instructions](../README.md)
