# Historical release notes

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
