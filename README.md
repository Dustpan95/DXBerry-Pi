# DXBerry-Pi

DXBerry-Pi turns a Raspberry Pi into a digital amateur radio station. Use its web
console to register radios, run digital-mode programs, monitor APRS, adjust audio
and send logged contacts to Wavelog or Cloudlog. You can operate a program in
the browser or connect a VNC viewer to its desktop.

[Download the current stable image](https://github.com/Dustpan95/DXBerry-Pi/releases/latest) · [Operator guide](docs/operator-guide.md)

Host a native Mercury HF gateway with a bulletin board, a two-way keyboard console and optional calling-channel visits. Call a station or join an incoming bulletin-board contact from the web page while the same modem holds the radio. The gateway records DATAC16 announcements, tests links on operator request, and exports measurements. [Mercury gateway setup](docs/mercury-gateway.md)

## Operating desks

| To operate | Open | Operator guide |
| --- | --- | --- |
| Mercury gateway, keyboard or files | Radio Desk → Mercury Gateway | [Connections and bulletin board](docs/mercury-gateway.md) · [Directed and broadcast files](docs/mercury-station-files.md) |
| Winlink mail | Programs → Pat → Winlink Mail. Compose offline, then choose Send & receive for Internet or radio delivery. | [Mailbox and drafts](docs/winlink-mail.md) · [Radio modems](docs/winlink-modems.md) · [Internet exchange and RMS directory](docs/winlink-internet.md) |
| Radio handoffs and scheduled mail | Modems → Assignment queue and mail schedule | [Station operations](docs/station-operations.md) |
| RTTY, MFSK pictures or weatherfax | Radio Desk → fldigi → Digital operating desk | [Operating controls](docs/fldigi-operating-desk.md) · [QSO logging, profiles and chart schedules](docs/fldigi-operating-profiles.md) |
| Aircraft HFDL, digital shortwave or satellite imagery | Programs → Receiver settings | [Live reception and recorded I/Q](docs/receive-station.md) |
| HF packet, routing and relay mail | Programs → choose the peer’s protocol | [LinBPQ](docs/linbpq-station.md) · [HF Relay Messenger](docs/hf-relay.md) · [JS8Mail, HRRM and ARDOP Mesh](docs/community-relays.md) |
| FreeDATA messaging and file transfer | Programs → FreeDATA | [FreeDATA station setup](docs/freedata.md) |
| Digital voice | Programs → FreeDV | [Voice setup and operating controls](docs/freedv.md) |
| VarAC keyboard contacts | Programs → VarAC with native XARA HF | [Radio profile and modem selection](docs/modems.md) |
| Software PACTOR and Robust Packet | Programs → Experimental HF modems | [Modems, supported connections and bench operation](docs/experimental-hf-modems.md) |

## Quick start

Use the [latest stable release](https://github.com/Dustpan95/DXBerry-Pi/releases/latest) for a supported 64-bit Raspberry Pi 2 (ARMv8 revision), 3 or 4. The image targets DietPi RPi234 ARM64. Older ARMv7 boards and Pi 5 are outside this image target. A new installation needs a writable boot drive, Ethernet, internet access and a browser. No development tools or project checkout are needed.

1. Download `DXBerry-Pi-<version>-rpi234-arm64.img.xz` and its SHA-256 file. Verify the checksum before flashing. Existing stations can use **Updates** to keep their data.
2. Flash the compressed image with Balena Etcher or Raspberry Pi Imager. This erases the selected drive. Skip OS customization. Reinsert the drive if needed to see the boot partition.
3. Open **START-HERE.html** on that partition in a desktop browser. It creates a local `dxberry.txt` for Ethernet/DHCP and UTC. Save it beside the page, check the exact filename and remove other copies containing the password. Alternatively, rename `dxberry.txt.example` to `dxberry.txt` and edit it in plain text. `PASSWORD` is required. Include `CALLSIGN` to seed program profiles.
4. Insert the drive, connect Ethernet, power on. First boot needs an Ethernet cable and internet access
   (DietPi installs packages and Graywolf is downloaded) and takes several minutes; WiFi is failover only,
   not usable for the first boot itself.
5. Look for `dxberry-pi` in the router’s client list. Open `https://<the Pi’s address>/` and sign in as `dietpi` with your configured password.
   The console provides a station certificate for your phone or computer. Follow **Trust the station on your LAN** below.
6. Open **Menu → Station → Radios**, connect the radio interface and register its sound card, CAT and PTT connections.
   An audio-only VHF interface can be registered without a CAT port. In **Programs**, install
   the application you want, then choose **Choose a program** or **Switch program** on the dashboard radio card.
7. For VHF APRS, assign the radio to Graywolf. Open its web interface on port 8080 with
   `WEBUI_USER` (default `admin`) and `WEBUI_PASSWORD` (defaults to `PASSWORD`).
   If you already built the channel in Graywolf, choose **Names only** wiring to keep it.
   Matching a registered radio's ID or unique display label to that channel name shows
   its packet counts on the radio card.

### Help on the Pi

Open **Menu → Help**. The operator guide is stored on the Pi and searchable without internet access. Search **Programs** by name or mode and filter by installation or running sessions. Each program links to its instructions. In the viewer and radio-linked operating pages, **Radio status** opens a read-only display of supported CAT readings. The last observed TX peaks are labeled separately and expire after 90 seconds. [Operator guide and examples](docs/operator-guide.md)

The console displays the station-wide `CALLSIGN` from `dxberry.txt`, with the
APRS SSID removed. For example, `N0CALL-10` appears as `N0CALL`. Configured
coordinates or a GPS fix supply the Maidenhead locator. The dashboard map marks
the center of the locator square. It works without an external map service.

If `dxberry.txt` is missing or has errors, the Pi boots on DietPi defaults instead (DHCP, hostname
`dxberry-pi`, login `root` / `dietpi`) and writes `dxberry-ERROR.txt` on the boot partition explaining why.
Until a valid `dxberry.txt` is applied, the Pi is reachable on your LAN with the stock DietPi
password, so fix the file and re-run rather than leaving it that way.
After a run, `dxberry-status.txt` on the boot partition says what was applied and what, if anything, failed;
if a step failed for a fixable reason (for example no internet on first boot), the secrets that step needed
are left in place in `dxberry.txt` so `sudo dxberry-provision` can be re-run over SSH once the problem is
fixed. Secrets that were successfully applied are replaced with `<applied>`.

## What `dxberry.txt` controls

Hostname, password, time zone; static address or DHCP; WiFi failover; callsign, position, beacon and
iGate server; the Graywolf admin account; and a few advanced seeds (SSH key, beacon path/symbol,
digipeater preset). See `boot/dxberry.txt.example` — every line is documented. Passwords are replaced with
`<applied>` after they are used.

It is a bootstrap, not a ceiling: Graywolf's web UI owns station configuration after first boot, and
`sudo dxberry-provision` re-applies an edited file without touching anything you changed in the UI.
`dxberry-provision --check` validates the config and prints it with secrets masked, without changing
anything; `--reseed` pushes the file's station/iGate/beacon/digipeater/position-log values into Graywolf
again.

## Networking

Ethernet is primary. If `WIFI_SSID` is set, `dxberry-netwatch` brings WiFi up on the **same address** only
while the cable has no link, and hands back to Ethernet when it returns — exactly one interface is ever
configured. `dxberry-netwatch --status` shows the current state; `--simulate eth0-down|eth0-up|off`
exercises failover without touching cables. Network settings live in `/etc/network/interfaces.d/`; leave
`dietpi-config`'s network menu alone, it does not know about the failover service. `eth0-down`
takes the address off Ethernet, so with no WiFi configured it would leave the Pi unreachable — it is
refused there unless you add `--force` from the console.

## Storage

Most logs live in RAM, the journal keeps up to 64 MB on the drive so a crash leaves evidence, swap is
on zram, and Graywolf's position log (on by default,
`POSITION_LOG=off` to disable) is kept in RAM too, so routine operation is gentle on SD cards and USB
drives. The position log survives a Graywolf restart, starts empty after a reboot, and never uses more
than 5% of RAM. Real state (Graywolf configuration, mail, logs you keep) is on disk.

## The station app

![DXBerry-Pi desktop dashboard with the W0BTE callsign, station map, live WSJT-X preview and FT-991 controls](docs/screenshots/dashboard-desktop.webp)

<details>
<summary>Phone dashboard</summary>

<img src="docs/screenshots/dashboard-phone.webp" width="360" alt="DXBerry-Pi phone dashboard in dark mode with W0BTE and a WSJT-X preview">

</details>

Browse to `https://<the Pi's address>/` (plain `http://` redirects there). Log in as `dietpi` with the
Pi's password.

### Trust the station on your LAN

Each Pi can issue its own HTTPS certificates. On the Pi's local console or a trusted SSH session, run
`sudo /opt/dxberry/bin/dxberry-trust enable`. This opt-in setup preserves operator-installed
certificates, keeps the signing key on that Pi, and prints the public root's SHA-256 fingerprint.
Trusting the root lets this Pi issue certificates your device will accept. Enroll only a station you administer.
A timer checks for changed addresses and renews the server certificate automatically.
The root and station key live in `/etc/dxberry/tls` and persist across DXBerry updates.

On iPhone or iPad:

1. In Safari, open `https://<the Pi's address>/station-ca.mobileconfig` and allow the download.
2. Open **Settings → General → VPN & Device Management**, select the DXBerry profile, and inspect its
   certificate details. Compare the SHA-256 fingerprint with the one from the Pi, then install the profile.
3. Open **Settings → General → About → Certificate Trust Settings**, enable full trust for that
   station, and reopen the dashboard. Repeat once for each device you want to trust this station.

For desktop clients, download `/station-ca.crt` and verify its SHA-256 certificate fingerprint
before trusting it. A script can trust this file specifically with `curl --cacert station-ca.crt`.

### WSJT-X integration on the LAN

DXBerry's HTTPS API uses the same address as the dashboard. `GET /api/version` is public.
For station data, log in with `POST /api/auth/login` (JSON fields `user` and `password`), retain the
session cookie, and include the station's origin in the `Origin` header when calling protected routes.
`GET /api/radio/<radio-id>/wsjtx` returns the native collection state. Live observations require
native status to be enabled for that radio. For example, with an authenticated cookie jar:

```sh
curl --cacert station-ca.crt -b cookies.txt -H "Origin: $STATION" "$STATION/api/radio/$RADIO/wsjtx"
```

Set `STATION` to the dashboard origin (such as `https://<pi-address>`) and `RADIO` to the radio ID.
WSJT-X's own protocol sends UDP *to a receiver*. For a LAN decoder or companion app, the WSJT-X UDP
Server setting must point at the computer running that receiver and its listening port. Changing
that destination can interrupt DXBerry native status. Port 2333 is the separate local QSO logging bridge.

The dashboard shows the station callsign, Maidenhead locator, clocks, radio controls and recent
contacts. The program monitor shows a read-only preview when a program window is running.
Choose **Open full screen** to operate the program. Use **Power on** or **Power off** on the radio card or at the top of its VFO page for supported radios. Expand **Radio controls** for program switching and radio settings.

Open **Station** for Graywolf, iGate and packet activity, radios and GPS, network status, Pi health,
versions, and service logs and controls. **Terminal** opens the Pi shell in a separate tab.

The terminal is a real root-capable shell for `dietpi` (which has sudo), exactly as over SSH.
The `CONSOLE=off` setting is still accepted in `dxberry.txt` but has no effect now.

The Radios card lists each radio DXBerry knows (its parts, rig, PTT, rigctld and frequency) with
**Give to Graywolf**, **Release**, **Edit** and **Remove**, and every USB radio interface that is
plugged in but not set up yet, with **Add**: a form filled from the interface's profile, with Hamlib's
searchable list of rig models. It says first when a change stops an application, and when Graywolf
has channels made by hand that a new DXBerry channel could compete with; **Add** notes that pinning a
sound card renames it at the next replug or reboot, which breaks a hand-made channel on it. All of it is
`sudo dxberry-radio` underneath; `sudo dxberry-radio models` lists the rig models.

The Settings section shows the Pi's own settings and changes its hostname, time zone, login password,
SSH key, GPS, position log and the console itself. They are written back to `dxberry.txt`, which stays
the one place they live, and applied by a setup run whose output the page shows; saving a setting
never upgrades Graywolf. Passwords are never shown back. The network settings (address, gateway, DNS
and WiFi) are shown there but, for now, changed in `dxberry.txt`: edit it, run `sudo dxberry-provision`,
then restart the Pi — an interface that is already up keeps its old settings until then. Station,
beacon, iGate and digipeater settings stay in Graywolf's own page. On the command line:
`sudo dxberry-config get`, `sudo dxberry-config set HOSTNAME=shackpi`, and for a password, without it
landing in the shell's history:
`read -rsp 'New password: ' p && printf 'PASSWORD=%s\n' "$p" | sudo dxberry-config set --stdin; unset p`.

The Updates card checks Graywolf, DXBerry, DietPi and the Debian packages against what is out (cached for
six hours; **Check now** asks again) and installs each after you confirm: Graywolf from its releases
(unless `GRAYWOLF_VERSION` pins it), DXBerry from the newest DXBerry release that carries an update
file (`dxberry-pi-<version>.tar.gz`, checked against its sha256; pre-releases only with **Include
DXBerry pre-releases** on), and system software with **Install system updates**. This action upgrades Debian packages and applies available DietPi releases and live patches. It is available even when only DietPi has an update. If a reboot is needed, choose **Restart the Pi** when you are ready. Each runs as a background
job whose output the page shows. A DXBerry update keeps the previous version for **Roll back**. The
checksum proves the file arrived intact, not who made it. On the command line: `sudo dxberry-update
check`, `sudo dxberry-update dxberry`, `sudo dxberry-update job`.

`sudo dxberry-status` prints the same report in a terminal, and
`sudo dxberry-status --json` gives it to scripts.

## Programs

[HF Relay Messenger](docs/hf-relay.md) shares a radio’s running HF packet modem for signed messages and store-and-forward delivery.

Open **Programs** to install or remove an application. The catalog includes weak-signal
software, keyboard and image modes, [FreeDV digital voice](docs/freedv.md), HF modems, VHF APRS, [Winlink Mail](docs/winlink-mail.md), rig control and logging.

Open **Menu → Modems** to inspect the installed engines and assign one to a free radio. [Background modems and radio assignments](docs/modems.md)

The [operator guide](docs/operator-guide.md) lists every program, where it opens and how to check it.

**Updates → Check now** checks individual program feeds as well as DXBerry releases.
Mercury checks both its modem and graphical client. Updating a running program
briefly restarts its managed sessions.

An in-place DXBerry update swaps the software under `/opt/dxberry`. Station
configuration stays in the boot configuration and `/var/lib/dxberry`. App
updates replace program files while profiles and QSO logs stay under
`/var/lib/dxberry-apps`. Local Wavelog also retains its database, configuration,
uploads and backups. A fresh SD-card image needs a separate backup and restore.

Choose a program for a radio with **Switch program** on the radio's card and it opens in its own browser tab through the console, so you
use it as if it were a window on the Pi, signed in with the same login as the console. Programs that support multiple instances can open on two radios at once.
The guide identifies programs with a single shared instance or modem. A program's own settings are kept when you remove it, so installing it again
picks up where you left off.

The logbook is one setting for all programs: this Pi's own Wavelog, or any Wavelog or Cloudlog you
already use. Contacts that WSJT-X, WSJT-Z and JS8Call log are sent to it, and held and sent later if it cannot
be reached; fldigi follows the same choice unless you changed it inside fldigi. The newest contacts show
on the DXBerry page. For RTTY, weatherfax and MFSK, open the [digital operating desk](docs/fldigi-operating-desk.md) on the assigned radio. On the command line: `sudo dxberry-app list`, `sudo dxberry-app install fldigi`, In RTTY mode, the receiver panel shows measured signal quality and the current squelch threshold side by side. Adjust audio tuning, AFC, reverse polarity, and squelch from the browser. The radio dial stays on its current frequency.
and `sudo dxberry-logbook get`.

Current release notes and image checksums are on [GitHub Releases](https://github.com/Dustpan95/DXBerry-Pi/releases). [Earlier release candidate notes](docs/release-candidates.md) are archived.

## HF chat and packet experiments

Under **Programs**, install the program you want. On the assigned radio’s card, use
**Switch program**, choose the program, then open its window. In the phone viewer,
slide one finger to move the pointer, tap to click, or hold and slide to drag.
Pinch or tap **+** and **−** to zoom, pan with two fingers, and tap the percentage to fit the whole desktop. Tap a field in the program, then **Keyboard** to type. Returning to the viewer after switching apps reconnects to the program on the Pi.

For WSJT-Z, choose **Programs → WSJT-Z → Install**, then **Switch program → WSJT-Z**
on the radio you want to use. Open its window from the program list and dismiss the WSJT-Z welcome dialog on first launch. WSJT-Z and WSJT-X
can both be installed. Each keeps its own preferences and QSO files for each radio.
WSJT-Z uses the station callsign, grid and logbook bridge on first setup. **Updates → Check now** checks the native ARM64 package feed for updates independently of station image releases.

For WSJT-X band activity on the radio page, initialize the station once with
`sudo /opt/dxberry/bin/dxberryd -wsjtx-initialize` if prompted. On the radio
card choose **Radio controls → Stop**, then **WSJT-X status → Review status
destination**. Check the existing primary UDP destination and select **Enable
status collection**. Return to the radio card and select **Start**. WSJT-X
uses the local collector while running and restores its original destination
on stop. The separate Wavelog logging port is unaffected.

### WSJT-Z timers and MQTT

On the dashboard, choose **Automation** on the radio's card. Select the schedule
time zone and enter a start time, a stop time, or both. Each timer repeats daily
unless you give it a one-time date. Clear its time and date to disable it.
**Power on the radio first** and **Power off after WSJT-Z stops** are independent.
Choose **Save automation** to apply changes. Assign WSJT-Z to the radio before
running a program action. Automation keeps that assignment even when WSJT-Z stops.
Supported FT-891 and FT-991 USB power control checks PTT before switching off.

**When WSJT-Z opens** selects the operating mode for the next fresh launch,
including dashboard, timer, MQTT and boot starts. **Manual** is the default.
On a personal phone or computer, select **Keep me signed in on this device for 30 days**
at login. Returning to Safari restores the live radio connection. Signing out ends that
device's session immediately. A shared browser can leave the box unchecked.

Open **Radio desk → Open VFO → Radio controls** and search for the setting you want.
For example, search **preamp**, choose a gain stage, and press **Apply**. The desk shows
the stages supported by the connected radio. **Refresh** reads the value again.
Meter readings have no Apply button. Radios using flrig can also open its front panel.

On the FT-891, search **Digital audio input** to choose **Front microphone** or
**Rear DATA jack**. Search **Digital push-to-talk input** to choose the keying line separately.
You can also search by front-panel menu number. The same picker includes VFO, clarifier,
filter, memory, meter, display and keyer settings. Memory forms accept frequencies in MHz and
channel names as text. Copy, store and reset actions require confirmation. Changing the radio
connection speed can require reconnecting the station at the new speed.

Use the desk's transmitter and antenna tuner controls for PTT and tuning. Start on-air CW
and voice memory playback at the radio. Available settings on other models depend on what
their driver exposes.

Under **Operating profile**, choose a digital mode and band. WSJT-Z uses its working
frequency table for the current region and mode. The Hamlib model determines which radio levels
are offered, including RF output power, RF gain, AF gain and squelch in percent. Compatible WSJT-Z packages also offer RF preamp and attenuator stages in dB.
Leave any field empty to retain its current setting. These per-radio choices apply on the next
manual, timer or MQTT launch. WSJT-Z checks requested radio levels before enabling automatic calling.

**Auto Call** listens for eligible stations and answers them using the program's
filters. **Auto CQ** enables transmit and starts calling CQ. Save the choice
while a session is running to apply it the next time that session starts.
The automatic choices require the WSJT-Z update available from **Programs**.

The Pi runs the timers with the browser closed. Times follow the selected zone's
daylight-saving rules. A repeated local minute runs once. Past times and skipped
spring-forward minutes are skipped. Saved settings survive Pi and application updates.

To use MQTT, enable **Accept commands from my MQTT broker**, select the allowed
program and power controls, and enter a broker address, port, TLS choice, optional
login, and topic prefix. TLS uses the Pi's trusted certificates. Use a broker
access rule that limits command publishing to your controllers. The page shows
the exact command and result topics for that radio and the last action result.

Publish MQTT 5 JSON commands with QoS 1 and retain off. For example, publish
`{"id":"evening-001","action":"stop_power_off"}` to
`<prefix>/<radio>/command` and subscribe to `<prefix>/<radio>/result` for the
matching ID, success flag and message. Use a fresh ID for each new request.
The Pi ignores retained commands and remembers handled IDs for seven days.

| Action | Effect |
| --- | --- |
| `start` / `stop` | Start or stop WSJT-Z and keep radio power as it is. |
| `radio_on` / `radio_off` | Change radio power independently. |
| `power_on_start` | Confirm power on, then start WSJT-Z. |
| `stop_power_off` | Stop WSJT-Z, confirm shutdown, then request power off. |

### RealVNC Viewer on the LAN

You can open the same program desktop in RealVNC Viewer and the browser at the
same time. To share every program desktop on one radio, install the optional server and run
the following on the Pi, substituting your radio name, physical LAN interface,
and station login. The login must belong to the `dxbscreen` group.

```sh
sudo apt install tigervnc-scraping-server
sudo /opt/dxberry/bin/dxberry-vnc enable-radio radio1 wlan0 dietpi
```

Open the program webpage and choose **Open in RealVNC**, or save the Pi's LAN
address in the viewer. Sign in with the specified Pi account and its password.
The same bookmark follows the radio’s active program on port 5900. The parallel
rig-control desktop (flrig) uses 5901. Programs added in later DXBerry releases
inherit this setting when they open a desktop. Web-only programs keep their own
webpages. Choose a different port pair with `--port` for a second radio. Connections use
RSA-AES encryption and accept clients from the selected LAN subnet. If the
subnet changes, run the enable command again. Run `dxberry-vnc disable-radio radio1`
as root to remove the radio-wide setting. Existing per-program settings take precedence.
Use `dxberry-vnc disable wsjtx-radio1` to exclude one session or
`dxberry-vnc enable wsjtx-radio1 wlan0 dietpi` to enable it explicitly.

Choose **Radio status** in the program toolbar to monitor the radio beside the
desktop or below it on a phone. **Pop out** opens the same readouts in a separate
window. The display uses the station’s shared CAT connection. On the FT-991 it
shows VFO, dial frequency, mode, passband, signal, supply voltage and PA current.
During TX it also shows SWR, measured RF output, ALC and compression. The FT-991
does not report temperature through Hamlib. Other models show the meters their
driver and radio support.

- **WSPR** is included with WSJT-X. Open WSJT-X and choose **Mode → WSPR**. For receive-only operation, leave **Enable Tx** off.
- **Mercury HF** opens Rhizomatica’s modem and chat client. Use its client window
  for direct ARQ chat or a broadcast. Both ends need Mercury. Automatic wiring
  uses the selected radio’s audio server and its rigctld endpoint for CAT PTT.
- **HF APRS / Packet** opens a graphical 300-baud Dire Wolf packet monitor.
  In **Programs**, start it on the HF radio and open its screen in the browser or VNC.
  Tune the radio to the network’s SSB data dial frequency. The activity list shows
  UTC, callsigns, packet types and content. Select a row to see the complete frame.
  Choose **Compose** to send an unacknowledged APRS message, a status report or a
  raw frame such as `YOURCALL>DEST,RELAY:hello`. A queued row means the frame was
  handed to the modem. The supplied profile sends no automatic beacons and enables
  no digipeater. Setting PTT to **None** disables playback and the composer.
  The local KISS port is 8311 while the program runs.

  ![HF packet activity with simulated message, position, and status frames](docs/screenshots/hf-packet.png)

- **JS8Call** supports directed relays for weak-signal messaging. For a first
  two-hop test, arrange a relay and destination on the same dial frequency.
  With one FT-991 you can listen and operate one end of that path.
- **VarAC with native XARA HF** runs on ARM64. From **Programs**, install **XARA HF**
  and **VarAC**. The XARA package supplies the modem for VarAC and a separate
  receive-only monitor. Start **VarAC** to use the modem for contacts.
  1. Enter your station callsign in station settings. In **Radios**, add or edit the
     radio, select its sound interface and PTT method, and choose **Full** wiring.
  2. Under **VarAC modem**, choose **Native XARA · use radio PTT** for contacts or
     **Native XARA · receive only** for monitoring. PTT set to **None** also selects
     receive-only operation. Dedicated DigiRig right-channel tone keying is
     receive-only with XARA. Use a supported PTT method for transmit. New radio profiles default to native XARA. On an
     existing profile, explicitly choose the native modem to migrate.
  3. **Switch program → VarAC** on that radio, then open its screen. DXBerry starts
     XARA at 500 Hz with the radio’s audio and keying settings and connects VarAC
     over loopback. The VarAC log shows **Connected to VARA modem**. **VARA HF**
     is the protocol name shown by the client.
  4. Set USB data mode. With CAT assigned, VarAC uses that radio’s Hamlib endpoint
     for calling and slot frequencies. With audio-only radios, tune manually. Choose a
     decoded CQ to connect, or use **Call CQ** on a clear calling frequency.
     For a manual slot change, tune to the frequency VarAC displays.

  Callsigns, audio device names and rigctld endpoints come from the operator’s
  station and radio profiles. Contacts and preferences are kept per radio.
  **Set up in VarAC** and **Names only** wiring leave modem selection to the operator.
  [Publisher downloads](https://www.varac-hamradio.com/download)

- **XARA HF** opened on its own is a receive-only monitor. It opens the native modem’s activity in a terminal.
  Choose it under **Switch program** to listen on the selected radio at 500 Hz
  bandwidth. XARA uses the radio’s receive stream and discards playback. Local
  clients can use command port 8300, data port 8301 and KISS port 8100 while
  the session runs.
  **Programs → Update** checks the XARA fork for a published VarAC-compatible
  ARM64 kit. The asset is named `xara-varac17-aarch64.zip`, its release asset
  label is the exact version in its VERSION file, and GitHub supplies its SHA-256.
  The bundled kit supports installation before a compatible release is published.
  The kit is built from the pinned DXBerry-Pi fork with the `varac-17` feature.
  Builds made from source can generate it with `build/build-xara-kit.sh` on
  ARM64 after installing Rust, `libasound2-dev`, and `libpulse-dev`.
  [XARA source](https://github.com/Dustpan95/xara/tree/d00900ab771c80f27c0a0b60664eff256ed32022)

On a Yaesu FT-991 with USB CAT and Hamlib selected, the dashboard radio card
offers **Power on radio** and **Power off radio**. Leave the radio’s DC supply on
and its USB cable connected for remote wake. The same controls are available
with `dxberry-radio power NAME on|off|status --json`. The station reads the power
state back over CAT and reports an unconfirmed result if the radio stops replying.

## Radio plumbing

`sudo dxberry-radio scan` lists the USB sound cards, serial ports and HID PTT interfaces currently
plugged in. `sudo dxberry-radio add radio1 --audio N --cat N` pins one as `radio1`, giving it a stable
name (`hw:RADIO1`, `/dev/dxberry/radio1-cat`) that survives a reboot or reconnect on the same USB port. If you move the interface to another physical port, edit its pin in Radios.
`--audio` and `--cat` also take a port path as `scan` prints it (`--audio usb-0:1.3:1.0`).
`sudo dxberry-radio claim radio1 graywolf` hands it to Graywolf, wiring receive/transmit audio devices, a channel and PTT
through Graywolf's API; `release` takes it back. A radio has exactly one owning application at a time,
handed over automatically (the previous owner is unwired first); rigctld runs for every pinned radio
regardless of ownership, since CAT control is not exclusive. `sudo dxberry-radio status` shows what is
present and who owns it.

GPS is configured through `dxberry.txt`: `GPS_DEVICE` (`auto`, `none`, `uart` for a receiver on
the GPIO serial pins, or a `/dev/tty...` path),
`GPS_BAUD`, and `GPS_PPS` (a BCM GPIO number for a 1PPS signal). gpsd feeds both chrony (system time)
and Graywolf (beacon position); `sudo dxberry-radio gps` prints the current fix.

See `docs/design/2026-09-09-radio-plumbing.md` for the full design.

## Building the image yourself

First run `station/build.sh` in a Linux Docker build container with Go and the
PAM/Opus development dependencies. It produces `dxberryd`,
`dxberry-wsjtx-settings` and `dxberry-preset` in `provision/bin`. Image/update inputs require real
ARM64 executables; the shell-only CI job uses disposable placeholders solely
for tree/archive tests. Run source checks and unit tests inside Docker.

```
sudo build/build-image.sh            # downloads and verifies the official DietPi image, injects /opt/dxberry
build/build-image.sh --check         # verifies the repository tree only (no root, no network)
build/build-image.sh --help          # --version, --dietpi-image, --keep-work
tests/run.sh                         # unit tests (bash, awk, jq)
```

Building needs root plus `losetup`, `xz`, `sha256sum`, `curl`, `partprobe`, `mount` and `udevadm` on the host.
Output goes to `out/DXBerry-Pi-<version>-rpi234-arm64.img.xz` and a matching `.sha256` file.

The Graywolf API integration check runs against a checksum-verified release in a
disposable container with no external network or radio devices. It covers first
wiring, repeat wiring with operator settings preserved, and removal without
changing unrelated channels. CI tests the latest Graywolf release, matching an
unpinned first boot. To run it locally from the repository root:

```sh
fixture_dir=$(mktemp -d)
bash tests/integration/download-graywolf.sh "$fixture_dir"
docker build -t dxberry-graywolf-api -f tests/integration/Dockerfile tests/integration
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$PWD:/repo:ro" -v "$fixture_dir/extracted:/graywolf:ro" \
  -e GRAYWOLF_TEST_BIN=/graywolf/usr/bin/graywolf \
  dxberry-graywolf-api bash tests/integration/graywolf-api.sh
```

The fixture's login and database are temporary and unrelated to any live station.

### Test an installed station

On a Pi with the catalog programs installed, the repository's
`tests/integration/station-program-smoke.sh` checks ten program windows and Pat's HTTP
interface. Run it with sudo from a checkout of the same release. The test needs Xvfb,
xdotool and the installed station runtime. It creates a temporary operator home, synthetic
audio and a dummy rig in a systemd service with private devices and networking. It also
checks that VarAC connects to the native XARA process. Graywolf's real API, the Pat web
proxy, program settings and release upgrades have separate integration jobs in CI.

## Layout

- `boot/` — files for the boot partition and DietPi's automation hooks
- `provision/` — the provisioner installed at `/opt/dxberry` (`dxberry-preboot`, `dxberry-provision`, `dxberry-netwatch`, `dxberry-radio`, `dxberry-status`, `dxberry-config`, `dxberry-update`, and `bin/dxberryd`, the station app built from `station/`)
  - `bin/dxberry-config` — settings management
  - `lib/settings.sh` — settings provisioning library
  - `bin/dxberry-update` — update check and install
  - `lib/update.sh` — update library
- `build/` — image build, and the update file (`make-update-tarball.sh`)
- `docs/design/` — design specifications; `docs/plans/` — implementation plans

## Credits and license

DXBerry-Pi is a thin layer over other people's work:

- [DietPi](https://dietpi.com) by MichaIng and contributors is the operating system. The image
  is the official DietPi Raspberry Pi 2/3/4 64-bit Trixie image with DXBerry-Pi's automation
  files added; DietPi does the installing.
- [Graywolf](https://github.com/chrissnell/graywolf) by Chris Snell provides APRS, the TNC and the web UI.
- [Hamlib](https://hamlib.github.io) (`rigctld`), [gpsd](https://gpsd.io) and
  [chrony](https://chrony-project.org) handle CAT control, GPS and time.

DietPi and Graywolf are GPL-2.0. DXBerry-Pi is licensed GPL-2.0-or-later; see `LICENSE`.

DXBerry-Pi was started by Dustin (W0BTE). Contributions and station reports are welcome.
