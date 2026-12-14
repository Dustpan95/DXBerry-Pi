# Mercury HF Gateway

A gateway gives an incoming Mercury ARQ caller a small public bulletin board. The station operator chooses the dial, modem bandwidth, operating hours and whether the station can answer. Interactive **Mercury HF** remains available as a separate radio-desk choice with its own configuration.

## Commission a station

1. Install **Mercury HF Gateway** from **Programs**. It installs the native modem without a graphical desktop. If **Mercury HF** is already installed, the gateway uses its existing modem. Register the radio's CAT and sound interfaces under **Radios**, select **Full** wiring, and verify its frequency reading, receive audio and PTT method. For automatic service use a simplex VFO and CAT-controlled PTT or a CM108/GPIO PTT pin managed by DXBerry's rigctld. Use a receive filter wide enough for the channel-busy detector (upstream recommends at least about 1.8 kHz). Set transmit drive and power for continuous digital duty.
2. Open **Programs → Mercury HF Gateway → Configure** for that radio. Enter the station callsign and Maidenhead grid. **Use current radio dial** copies a recent CAT reading and its supported upper-sideband mode into the form. You can also type the dial in MHz or include a unit, for example `10.135`, `10135 kHz` or `10135000 Hz`. All three resolve to 10.135 MHz. For numbers of 1000 or more, include the unit. Check the preview before saving. The form checks the selected radio’s reported tuning ranges when available. Choose the supported upper-sideband/data mode for the radio and the maximum occupied modem bandwidth. Confirm frequency, automatic-control privileges and occupied bandwidth for your licence and region. The public image has no default gateway channel.
3. Save the profile. On the **Radio desk**, use **Switch program → Mercury HF Gateway**. Saving a profile alone does not assign the radio. On initial assignment the gateway tunes the radio through CAT and verifies the readback before starting Mercury. If tuning fails, Station activity identifies the requested and reported dial or mode. Correct the profile or the radio, then save to retry. Existing profiles and API requests keep exact integer Hz. **Monitor** is the initial operating state. **Answer addressed ARQ calls automatically** permits solicited replies. **Allow callers to post** enables public incoming text. A caller using a compatible Mercury version connects to the configured callsign on the same dial. Mercury 1.9.27 requires a peer with compatible ARQ protocol (1.9.26 cannot connect).
4. Open **Open gateway** on the radio card. Check the state, signal and busy indication. A known caller or a controlled audio link can verify a contact. An unanswered quiet channel alone provides no end-to-end evidence.
5. To schedule the gateway, set opening and closing times and an IANA time zone. Blank times mean continuous operation while assigned. An earlier closing time spans midnight. Local wall-clock time follows daylight-saving changes. At closing the modem stops, an active session ends, and the radio stays reserved. **Release** or **Switch program** on the desk returns it to another application. Editing the active profile restarts the modem with the saved settings.

## Check or adjust the channel detector

From **Radio desk**, choose **Open gateway**. The **Channel detector** meter updates automatically, including on a quiet channel. The large number is the strongest 150 Hz receive band between 300 and 2700 Hz minus the estimated noise floor. Both use Mercury’s own live spectrum scale. For example, a peak of −54 dB and a floor of −58 dB put the signal 4 dB above the noise. With a busy threshold of 10 dB it needs another 6 dB to reach the trigger. The signal must also remain above the threshold for the configured time.

Use the **−** and **+** buttons or type a threshold. The preview immediately compares your proposed setting with the current signal. **Apply detector settings** saves the receiver controls separately from the operating profile. The solid line on the one-minute plot is the running busy threshold. The trace shows each second’s highest reading. **Receiver filter and detector timing** contains the release margin and delays.

Mercury 1.9.27 publishes its FFT continuously and its exact internal floor on measured transitions. Until Mercury reports a transition, DXBerry estimates the current noise using the lower quarter of the measured bands. Each native transition supplies an exact reference. From that point DXBerry follows Mercury’s asymmetric floor tracking on the incoming spectra. The live floor is an estimate between transitions. **Busy** and **Clear** are the modem’s latched reports. Before the first report, **Below busy threshold** or **Above busy threshold** describes the live comparison. During a call, transmit, digital silence or missing data, the page explains why a reading is unavailable. The spectrum connection stays inside the per-radio private modem network. The meter never authorizes a transmission.

Under **Modem transitions and audio checks**, **Last measured change** shows the native Mercury noise floor, peak and quietest bands, their audio frequencies, the peak above the floor and the number of bands over threshold. The time belongs to that change. Mercury 1.9.27 emits these measurements on detector transitions. A channel can remain busy for minutes without producing a new set. A busy indication alone does not identify a station.

Choose **Measure receive audio** for a fresh two-second sample from the assigned radio while it is listening. Check RMS and peak in dBFS, clipped samples, the strongest 150 Hz band and how far it stands above the lower quarter of the passband. Zero dBFS is full scale. The modem tracks its own noise floor over time. The sample is an independent check of what is arriving now. DXBerry stores the numbers and discards the audio. The JSON and CSV reports include these checks, a bounded history of measured transitions and the saved detector settings.

| Control | DXBerry default | Effect |
| --- | --- | --- |
| Radio receive filter | Use radio setting | Shows the width reported by CAT. To request a width, enter one supported by the radio in this mode. DXBerry checks the readback before opening the modem. Clear the field to resume using the radio’s setting. |
| Busy threshold | 10 dB | Peak above the tracked noise floor needed to declare busy. Range 3–40 dB. |
| Clear margin | 3 dB | Subtracted from the busy threshold to release. The default clears below 7 dB above the floor after the hold time. Range 0–20 dB. |
| Time to declare busy | 300 ms | How long the signal must exceed the threshold. Range 0–5,000 ms. |
| Time to declare clear | 1,500 ms | How long it must remain below the release threshold. Range 0–10,000 ms. |
| Relearn the noise floor | Off | Enables Mercury’s reseed on LISTEN OFF. DXBerry also starts a new modem on each completed channel visit. |

Mercury measures roughly 300–2700 Hz of receive audio at every modem bandwidth. If a quiet dial repeatedly reads busy, first check the reported **radio receive filter** and the receive audio. A 500 Hz modem can use a wider receiver passband. For example, if the radio supports a 3000 Hz receive filter, that is a reasonable starting point while diagnosing a narrow filter. After widening, the tracked floor can take a couple of minutes to catch up. Compare a fresh sample and the modem’s next change before raising the threshold. Change one setting at a time and choose **Apply detector settings**. **Restore detector defaults** fills in the original values for review before saving.

DXBerry checks the installed modem for each supported setting. Channel detection stays enabled for automatic answers, beacons, scheduled visits, and directed tests. Stationary receive-only monitoring can disable it. A detector-only or filter-only edit is applied when the host is idle. [Mercury channel detector](https://github.com/Rhizomatica/mercury/blob/v1.9.27/docs/TNC.md#busy-on--busy-off)

## What callers can do

To post from the station, open **Public messages** at the bottom of the gateway page, enter **New station post**, and select **Post to bulletin board**. The page displays its message number and saved station callsign. Posting locally writes to the board without keying the radio. **Allow callers to post** controls incoming posts. **Public station bulletin** under **Operating profile** sets the standing text returned by INFO.

From a compatible caller’s TNC, set your own callsign and matching bandwidth, then issue `CONNECT <your-call> <gateway-call>`. After `CONNECTED`, send these commands as text over the data connection.

| Command | Response |
| --- | --- |
| HELP | Available commands |
| INFO | Operator's station bulletin, or callsign and grid |
| LIST | Ten newest public message numbers and claimed sender calls |
| READ number | Read a public message |
| POST text | Leave one short printable ASCII public message when posting is enabled |
| BYE | Close the ARQ connection |

Callsigns identify what the remote modem reported. The board offers no private mailboxes or sender authentication. The host retains up to 100 public posts and 200 contacts and heard entries per radio. It bounds input lines, requests and reply bytes per connection. A session has a 15-minute operating limit plus a short disconnect interval. The modem keeps encryption off. The authenticated local operator can place a keyboard call. Remote board commands are limited to the documented operations.

## Discovery and measurements

Basic CQ receptions enter the heard list. **Decode additional frames** enables Mercury's passive MONITOR decoders and costs extra CPU. On builds supporting upstream PR #733, received gateway frames can include the announced frequency, locator, bandwidth and SNR. Received CQ frames without an announced frequency use the station's current dial. The feature check looks for the actual beacon parser in the installed native executable, including backports. Mercury 1.9.27 predates that parser.

**Send automatic gateway beacons** is off initially. Enabling it requires an operator-selected frequency, automatic answering, a capable build and local authorization for automatic beacons. For example, US operators must consider the band segments and conditions in §97.203 separately from permission to operate an automatically controlled digital station. Mercury sends its native randomized 120–3600-second beacon only when listening on a clear channel. It does not advertise on a universal calling frequency or enroll the station in a directory. DXBerry does not synthesize periodic CQs on older builds.

The status page shows the last measured SNR and modem bitrate, modulation from Mercury's BITRATE mode code, busy state and pending bytes. Host byte counts are application bytes. Disconnect retries and repeated requests for an unheard round come from explicit modem diagnostic events. The current TNC protocol has no total payload retransmission counter. Missing measurements display a dash. Reported sender identities and discovery frames are informational.

[Mercury TNC reference](https://github.com/Rhizomatica/mercury/blob/v1.9.27/docs/TNC.md) · [Discovery discussion #553](https://github.com/Rhizomatica/mercury/discussions/553) · [Native gateway beacon](https://github.com/Rhizomatica/mercury/blob/mercuryv2/docs/GATEWAY-BEACON.md)

## Operation and recovery

The ordinary DXBerry program assignment owns the radio, including its per-radio rigctld, sound server, update locks, boot enablement and USB reconnection handling. The headless session supplies one private Unix CAT relay. A companion systemd service runs the native modem and inbound host with a private network and no physical device access. Its TCP control, data and broadcast sockets cannot be reached from the LAN or the Pi's normal loopback. Audio crosses the same per-radio Unix PulseAudio socket used by interactive programs. The station's authenticated web console reads bounded status and history. The service does not start a graphical session or VNC server.

The CAT relay checks the schedule, simplex selection, dial and mode again before forwarding a key-on command. A profile revision, a closed schedule window, audio/CAT loss or an unconfirmed dial stops the modem. While the operator changes the dial, the gateway waits for the configured channel. It waits through a modem failure and reopens the listener. Physical PTT supervision combines Mercury's keydown limit, a host watchdog and an explicit unkey on teardown. Native channel detection is enabled. Mercury's ARQ timing governs replies to an incoming call; energy during a live link can be the peer itself.

The update archive and fresh image carry the host, CLI, console and unit. Publishing or installing the software does not arm a new gateway. The shared signed Mercury package updates from Programs. Profile and SQLite history live under the program user's home at `.local/share/dxberry-gateway/<radio>/`; include that directory in station backups. The gateway never reads or overwrites the interactive Mercury INI. For troubleshooting, inspect `journalctl -u dxberry-mercury-gateway@<radio>.service` and the corresponding `dxberry-screen@mercurygw-<radio>.service`.

## LinBPQ and Winlink

LinBPQ's native VARA external-port driver sets MYCALL and LISTEN ON, consumes BUSY notifications and routes incoming calls to configured node applications. It can therefore act as Mercury's single control/data client. Upstream documents its use at scanning BBS stations, including PENDING, CANCELPENDING and disconnect timing. That makes LinBPQ a candidate for routed packet mail, a fuller BBS, or a separately authorized Winlink gateway. DXBerry supplies the built-in inbound host in this release. Attaching LinBPQ concurrently would compete for Mercury's single client and introduce a second authority for scanning, tuning and beacons. A future selectable LinBPQ host should run inside the same modem namespace, retain DXBerry radio ownership, and keep forwarding and any Winlink credentials explicit. Winlink RMS operation additionally requires authorization, compatible forwarding software and Internet routing; installing this feature does not register an RMS.

[LinBPQ VARA driver](https://github.com/g8bpq/linbpq/blob/master/VARA.c) · [Upstream gateway and LinBPQ notes](https://github.com/Rhizomatica/mercury/blob/v1.9.27/docs/WINLINK.md#scanning-bbs-software-bpq32)

## Calling-channel discovery

The gateway can visit up to 16 operator-selected calling dials in rotation. In **Calling-channel visits**, enter comma-separated frequencies using the same units as the home dial, time at home between visits, time on the calling channel and a random offset. Each home interval is drawn uniformly within that offset. There is no universal calling channel or network time-slot assignment. An operator who runs the service on one band can enter only that band's locally agreed dials.

**Receive only** is the initial setting for visits. The home ARQ service can still answer when it returns. **Only when I request one** enables the announcement button during a clear, eligible visit. An expired request is discarded. **Once per eligible visit** allows at most one unsolicited announcement per visit. Use it only where your jurisdiction permits automatic beacons, on suitable bands and with appropriate identification and station control. The calling-channel scheduler and the independent home beacon timer are mutually exclusive.

Mercury's native timer accepts a fixed advertised frequency via `[beacon] frequency_hz`. Its initial delay, random interval and busy retry are internal. The published TNC interface provides neither a scheduled-at-time command nor an acknowledgment for an on-demand native gateway beacon. For timed visits DXBerry keeps that timer off, tests the actual modem's `BEACONMODE 8` command, and submits a single upstream layout-2 station message over the private KISS broadcast interface. The advertised frequency is the service dial. Once permitted, the CAT relay allows one key-on within two seconds. Busy or pending activity invalidates permission. Each visit uses a separate modem process so a broadcast delayed inside Mercury cannot go out later on the home dial. Receive-only stations can decode raw layout 2 even on versions without the newer monitor formatter.

Before a hop the host waits for idle ARQ, an empty transmit queue, fresh control telemetry and a quiet channel. A pending decoder or call holds the visit until released. The host pauses listening and checks for activity racing the acknowledgment, stops the modem, then checks the same radio's frequency, sideband, simplex and PTT before the CAT write. It confirms the target by reading it back. A busy channel can extend the dwell. During any visit a single receiver is deaf to calls on its home frequency. Only an addressed attempt actually observed by the modem is countable as a missed call.

### Developer reports

The heard list keeps the latest observations for 200 distinct station and service-dial pairs per radio. The diagnostic log also retains the last 400 individual announcements and 600 measurements. It records received dial and advertised dial separately, with UTC, callsign, bandwidth, grid and SNR when the modem supplies them. Unknown values remain empty. The KISS payload carries no SNR. A detailed monitor report of the same frame can supply it. Ordinary CQs and HERMES position messages do not count as gateway announcements.

The latest earlier announcement from the same peer within 24 hours is recorded with a subsequent incoming contact or observed missed call. This association identifies a peer by callsign and time. The outbound test below can verify a link on the advertised dial. Setup time runs from the observed pending indication to connection. Duration runs from connection to close. Host throughput uses payload bytes in both directions over that duration; Mercury's reported bitrate is a separate measurement.

**Download CSV** or **Download JSON** captures retained announcements, contacts and diagnostics, including missed addressed calls, busy deferrals, retune readback latency, modem version, CPU utilization and observed audio failures. CPU is modem process time divided by wall time (100% is one core). A submitted announcement and an authorized CAT key are separate observations. Neither alone proves a remote receiver decoded it. Reports are generated locally and exclude public post contents, operator bulletin text and credentials.

The ARM64 integration bench runs two native modems on virtual PulseAudio and a dummy Hamlib radio in a network-isolated container. It exercises discovery, operator-requested transmission, correlated ARQ contacts and return to the home channel.

### Test an advertised gateway

Enable **Allow operator-directed ARQ link tests** to add **Test ARQ** to eligible heard entries. Confirm the remote callsign, advertised dial and bandwidth. The option starts off. Each test requires a fresh operator request at an idle home station and an announcement heard within 24 hours. A probe uses the same owned CAT/audio path and simplex checks as a visit. The radio returns home after the test. No program runs a series of calls automatically.

The host calls the advertised peer once through Mercury, counts any received greeting and disconnects after ten connected seconds. It sends no application text. A link with no payload can therefore show zero host throughput. Reports label the experiment as outbound and retain the exact announcement, dial, call outcome, elapsed setup and connected duration. A busy test dial is recorded as a deferral. An unsuccessful handshake is recorded separately from a completed link.

## Keyboard contacts

Open **Mercury HF Gateway** on the radio desk. The **Station contact** panel shares the running modem with the bulletin board. To call an operator, enable addressed calls, select their callsign (including the SSID if used), make sure both stations use compatible Mercury versions and the same service dial, and choose **Call station**. Confirm the dial and bandwidth. A call requires a clear report from the native modem, an idle simplex radio and an open operating window. Dial changes still go through the operating profile.

Watch **Transmitting · PTT on** at the top of the gateway page. A disconnect can arrive while the modem is still sending the final frame. The indicator stays visible until release. An unanswered outbound call times out at 60 seconds. DXBerry stops that modem instance, releases PTT and verifies the radio is idle before listening again. The contact history records **No connection**. A new call requires another request.

A caller can use `CHAT` to page you while using the board. Choose **Join incoming contact** to talk on the established link. Type a line and choose **Send message**. The transcript distinguishes the remote station, the board and your keyboard. **Disconnect** ends the contact and the same modem listens again. Opening the page, changing browser tabs or reconnecting a browser takes no radio action. Lines are kept in the bounded live transcript, separately from public posts and diagnostic exports. An indication that a send was submitted means the local modem received it.

## Exchange Winlink mail through the running Mercury gateway

Open **Programs → Pat → Winlink Mail** to read your mailbox or queue a message. Follow **Exchange via Mercury** for the assigned radio. The **Station contact** panel shows the service dial and bandwidth. Enter the other station's callsign, including its SSID. Choose **Exchange RMS mail** for a gateway explicitly offering Mercury and Winlink, or **Exchange peer mail** for another operator running a compatible Winlink peer on Mercury. A regular Mercury bulletin board answers keyboard commands. For Pat-to-Pat contacts, select **Direct to peer station** when composing in Winlink Mail.

Open **Winlink Mail → Account** to set the callsign and secure login password. Use the same callsign for Pat and the gateway. Complete any first-time Winlink account confirmation in Pat. An RMS call also needs the account's secure login password in Pat. Both stations must already be listening on a compatible dial and bandwidth. The confirmation button starts one addressed call after the channel, CAT readback, schedule and mailbox checks pass. **Disconnect** ends that exchange. Reloading the page leaves the session running.

The existing gateway retains its assignment and supervises CAT and PTT throughout the exchange. Pat runs in the gateway's private network namespace with the normal mailbox and a session-specific profile. The ordinary Pat/ARDOP session and Mercury serialize use of the account. Read **Sent**, **Inbox** and **Outbox** to check what Pat actually exchanged. The contact history records the peer, byte counts and Pat’s exchange result, including sent and received message counts when available. Mail contents stay out of gateway transcripts and diagnostic exports. Providing an RMS server requires separate forwarding software and operator arrangements.
