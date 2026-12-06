# DXBerry-Pi

A Raspberry Pi image for amateur radio digital modes that is easy to stand up and impossible to outgrow.

Flash it, edit one text file, boot. Minutes later the Pi is on your network at a fixed address running
[Graywolf](https://github.com/chrissnell/graywolf) (APRS iGate / digipeater / TNC with a web UI). The OS is
stock [DietPi](https://dietpi.com) with SSH; every application keeps its own real configuration surface;
every default this image applies lives in this repository.

## About this project

DXBerry-Pi is something W0BTE (Dustin) put together for fun: one Pi, one text file, a working
digital-modes station. It is not a product and has no roadmap promises. If you have a
better way to do any of it, or something is broken, open an issue or a pull request.
Suggestions are welcome.

## Quick start

1. Download `DXBerry-Pi-<version>-rpi234-arm64.img.xz` from the Releases page (Raspberry Pi 2/3/4, 64-bit).
2. Flash it with Balena Etcher or Raspberry Pi Imager.
3. Open the boot partition. Rename `dxberry.txt.example` to `dxberry.txt` and fill it in — `PASSWORD` is
   the only required line. Windows Notepad is fine.
4. Insert the drive, connect Ethernet, power on. First boot needs an Ethernet cable and internet access
   (DietPi installs packages and Graywolf is downloaded) and takes several minutes; WiFi is failover only,
   not usable for the first boot itself.
5. Open `http://<the Pi's address>:8080` for Graywolf (login `WEBUI_USER`, default `admin`, and
   `WEBUI_PASSWORD`, which defaults to the same password as `PASSWORD` if left blank). Open
   `https://<the Pi's address>/` for the DXBerry console (your browser may warn about the Pi's
   self-signed certificate; log in as `dietpi` with your `PASSWORD`). SSH as `root` or `dietpi` with
   your password.
6. In Graywolf, use **Detect Devices** to pick your sound card and PTT. Everything else is already seeded
   from `dxberry.txt` (callsign, iGate, position beacon) when `CALLSIGN` is set.
   The radio desk shows the channels reported by Graywolf, including their receive and transmit
   counts. For a registered radio assigned to Graywolf, matching its radio ID or unique display
   label to the channel name puts those counts on the radio card.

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

Besides Graywolf, the DXBerry page can install the ham programs you run on a radio: WSJT-X, WSJT-Z, JS8Call,
fldigi, flrig, QSSTV, Pat (Winlink email), and Wavelog (a logbook that lives on this Pi). Nothing is
installed until you ask: the Programs card lists them, and **Install** and **Remove** work like the
Updates card, as a background job whose output the page shows. WSJT-X, JS8Call, Pat and Wavelog come
from their authors' newest release; fldigi, flrig and QSSTV come from Debian, in the version Debian
ships. **Updates → Check now** reads those feeds and offers each available app
update independently of the DXBerry release. Mercury checks both the modem and
its UI in the Hermes APT repository. Installing an update restarts any managed
sessions that were using that program.

An in-place DXBerry update swaps the software under `/opt/dxberry`. Station
configuration stays in the boot configuration and `/var/lib/dxberry`. App
updates replace program files while profiles and QSO logs stay under
`/var/lib/dxberry-apps`. Local Wavelog also retains its database, configuration,
uploads and backups. A fresh SD-card image needs a separate backup and restore.

Choose a program for a radio with **Switch program** on the radio's card and it opens in its own browser tab through the console, so you
use it as if it were a window on the Pi, signed in with the same login as the console. Each radio keeps
its own copy of a program, set up with your callsign and grid square and wired to that radio's sound
card and rig control, so two radios can run two copies side by side. Pat and QSSTV can only be given
to one radio at a time. A program's own settings are kept when you remove it, so installing it again
picks up where you left off.

The logbook is one setting for all programs: this Pi's own Wavelog, or any Wavelog or Cloudlog you
already use. Contacts that WSJT-X, WSJT-Z and JS8Call log are sent to it, and held and sent later if it cannot
be reached; fldigi follows the same choice unless you changed it inside fldigi. The newest contacts show
on the DXBerry page. On the command line: `sudo dxberry-app list`, `sudo dxberry-app install fldigi`,
and `sudo dxberry-logbook get`.

## Release notes for 0.5.0-rc4

- **Logs now survive a crash.** The journal keeps up to 64 MB on the drive instead of RAM, so a Pi that
  locks up leaves its last logs behind. `sudo journalctl -b -1` shows the boot before this one. Writes to the
  drive stay small: the journal saves once a minute, or at once for a critical message, so the last
  minute before a sudden hang can be lost.
- **Graywolf's logging is capped.** A failing sound card can make Graywolf log thousands of lines a
  minute; it now gets about 400 lines a minute and the journal notes how many it dropped.
- **Less work while a page is open.** The status check runs every 30 seconds instead of every 10 and starts
  far fewer commands. A hidden tab disconnects, which drops the check to once a minute, unless it holds
  a radio, transmits or plays audio: those stay connected, so hiding a tab never drops the radio or ends
  a transmission.
- **Known issue:** on the test Pi Graywolf 0.14.14 opens its USB sound card with a 10 ms buffer and
  reports `alsa::poll() returned POLLERR` many times a second. It did not decode a frame while this was
  checked. This is under investigation, and the log cap limits the noise, not the cause.

## Release notes for 0.5.0-rc3

- **Browser audio:** every radio page has a speaker. Any logged-in user can listen, in up to four tabs
  per login on each radio (Opus over WebRTC, one stream per tab). Nothing is recorded or stored. The
  dashboard's **Listen** opens the radio's page, and the first tap there starts the sound (a browser
  plays sound only after a tap on the page itself).
- **Each radio with a sound card gets its own sound server,** started at boot and when the radio is
  added or plugged in, and stopped when it is unplugged or removed. A radio whose sound card Graywolf
  uses has no browser audio. A radio owned by a program gets its sound server from that program's
  window: if the Pi restarts, or the radio is unplugged and plugged back in, while the window is not
  running, that radio has no browser audio until the window starts (JS8Call, fldigi, QSSTV) or has run
  and closed (WSJT-X, Pat), or the radio is released.
- **Hold-to-talk PTT** for the radio's transmitter owner. The microphone is asked for once (the
  **Microphone** button or the first PTT press) and released when you stop listening; it is used only
  while PTT is held. A press right after **Listen** waits up to two seconds for the browser's audio to
  reach the station before the radio is keyed. The page sends a heartbeat every 5 seconds, and PTT
  drops after 7 seconds without one, at the radio's PTT timeout (from the per-radio settings, 180
  seconds by default), when the owner's tab closes, on **STOP** from any tab, and on an SWR trip. The
  SWR limit from the per-radio settings is enforced where the radio can read SWR: three readings in a
  row over the limit unkey the radio and latch until you change band, tune the ATU, or confirm an
  override. PTT sends no PTT command to VOX and "none" radios; a VOX radio keys itself on the audio the
  page sends while PTT is held.
- **Phones need the station's certificate trusted.** A browser only hands out the microphone on a page
  it trusts: with the self-signed certificate still untrusted, listening may work but the microphone
  is refused. Complete the LAN trust setup above before using PTT.
- **WSJT-X and Pat take the sound card.** While one of them runs there is no browser audio for that
  radio, and the page says which program has it. JS8Call, fldigi and QSSTV share the card with the
  browser. flrig (rig control) opens no audio, so browser audio carries on while it runs.
- **A program that stops while it transmits no longer leaves the radio keyed.** When a program window
  stops (**Stop** on the Programs page, or an update restarting it) on a radio keyed over CAT, the
  radio is unkeyed. flrig's own window is the exception.
- **Firewalls:** audio uses UDP ports 50000 to 50199 on the LAN, host addresses only (no STUN or TURN,
  so no internet is involved). Allow that range between your phone or computer and the Pi.
- **Two radios at once,** each in its own tab, get their own sound server and their own audio stream.
- **Tune** still works only in FM and AM (since rc2).
- **An update restarts any running program windows once;** they come back within seconds. It installs
  the audio packages (libopus and PulseAudio) when they are missing, refreshing the package lists
  first. If the new station app still cannot start, the update says so and keeps the running one, so
  the Updates page and **Roll back** stay reachable.
- **Not yet checked on hardware:**
  - listening in a real browser, and audio quality;
  - latency: from a press to the radio keying, and through the transmit path (a 100 ms budget);
  - the microphone path to a real radio, and a VOX radio keying on the page's audio;
  - iPhones: listening in Safari (the radio plays through Web Audio) and the 20 dB duck while you
    talk;
  - PTT from Safari on an iPhone, which needs Safari to send audio for a muted microphone;
  - the keying tone for DigiRig radios set to tone keying (`digirig_tone`: 1 kHz at -6 dBFS on the
    right channel; your speech goes to both channels);
  - the "Receiving" line and the level meter against a real radio's noise floor;
  - the SWR guard against a real mismatch.

  The hardware check before the final 0.5.0 release covers what a radio on a USB sound card can show;
  the SWR guard and the DigiRig tone need hardware it does not have.

## Release notes for 0.5.0-rc2

- **A live VFO page for each radio:** frequency readout and dial, bands, modes, filter, levels, S-meter
  and ATU. **Tune** sends a carrier in FM or AM for up to 10 seconds, and **STOP** works from any tab.
- **One transmitter owner per radio.** A tab takes over the radio to transmit and releases it when done.
- **Per-radio station settings:** SWR limit and PTT timeout. The guards that use them arrive in the
  next release.
- **Re-probe** a radio from its page to read its rig again.
- **The sound card's name is restored when a radio is removed.**
- **Tune is refused in SSB, CW and data modes**, since PTT alone makes no carrier there.
- **Known gap:** nothing on the page yet shows the station's own transmissions (rc3).

## Release notes for 0.5.0-rc1

- **The station app replaces Cockpit, and the update removes Cockpit.** Log in at the same address with
  the same password. A user can log in when the password is right and the user is an administrator
  (in group `sudo`, or allowed to run commands through `sudo`, as `dietpi` is); root cannot. The
  dashboard, radios, settings, updates, the Graywolf and service controls and logs carried over.
  Program windows (noVNC) open from the programs list on the page, and the terminal is part of the page.
- **One new certificate warning per browser.** Cockpit's certificate is gone; the station app made its
  own, so each browser asks once more.
- **The terminal** is part of the page, a real shell for `dietpi`, as over SSH.
- **Ports 443 and 80 are nginx now**, which forwards to the station app. Bookmarks still work.
- **Nothing changes for your radios, programs, Graywolf or the logbook.**
- **Rolling back to 0.4.x** through the Updates page first removes the station app (its service and
  its nginx site), then runs 0.4.x's own setup, which installs Cockpit again. The station certificate
  stays in `/etc/dxberry/tls`.
- **Not in this release candidate:** the VFO page, audio and PTT arrive in rc2 and rc3.

## Release notes for 0.4.0-rc1

- **Recent contacts from a Wavelog logbook can take up to five minutes to show** on the dashboard:
  the Pi fetches them on the same five-minute schedule it uses to send waiting contacts.
- **Log out of the console and back in once** after the first program is installed, before you open
  a program's tab. Installing it lets your login open program windows, and a login that started
  before that cannot yet; the tab says so.
- **Ports 8081 and 8082** answer on your network once Pat (8081) or Wavelog (8082) is installed. Both
  ask for the console's login first.
- **Before you roll back to 0.3.x**, set every radio to Graywolf or to No program. 0.3.x does not
  know the programs, so a radio left with one would have nothing running it.
- For a Wavelog or Cloudlog server on your network, open **Programs → Logbook → Use my own…**.
  To use an `http://` address, select **Allow HTTP on my LAN**. Enter the address and API key,
  then select **Save**. The Pi accepts private IPv4 addresses, IPv6 unique-local addresses, and
  names that resolve to those addresses. HTTP sends the key without encryption.

## HF chat and packet experiments

Under **Programs**, install the program you want. On the FT-991 radio card, use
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
name (`hw:RADIO1`, `/dev/dxberry/radio1-cat`) that survives replugging into a different USB port.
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
