# Mercury HF Gateway

A gateway gives an incoming Mercury ARQ caller a small public bulletin board. The station operator chooses the dial, modem bandwidth, operating hours and whether the station can answer. Interactive **Mercury HF** remains available as a separate radio-desk choice with its own configuration.

## Commission a station

1. Install **Mercury HF Gateway** from **Programs**. It installs the native modem without a graphical desktop. If **Mercury HF** is already installed, the gateway uses its existing modem. Register the radio's CAT and sound interfaces under **Radios**, select **Full** wiring, and verify its frequency reading, receive audio and PTT method. For automatic service use a simplex VFO and CAT-controlled PTT or a CM108/GPIO PTT pin managed by DXBerry's rigctld. Use a receive filter wide enough for the channel-busy detector (upstream recommends at least about 1.8 kHz). Set transmit drive and power for continuous digital duty.
2. Open **Programs → Mercury HF Gateway → Configure** for that radio. Enter the station callsign, Maidenhead grid and dial frequency in **Hz**. Choose the supported upper-sideband/data mode for the radio and the maximum occupied modem bandwidth. Confirm frequency, automatic-control privileges and occupied bandwidth for your licence and region. The public image has no default gateway channel.
3. Save the profile. On the **Radio desk**, use **Switch program → Mercury HF Gateway**. Saving a profile alone does not assign the radio. On initial assignment the gateway tunes the dial and verifies the readback. **Monitor** is the initial operating state. **Answer addressed ARQ calls automatically** permits solicited replies. **Allow callers to post** enables public incoming text. A caller using a compatible Mercury version connects to the configured callsign on the same dial. Mercury 1.9.27 requires a peer with compatible ARQ protocol (1.9.26 cannot connect).
4. Open **Open gateway** on the radio card. Check the state, signal and busy indication. A known caller or a controlled audio link can verify a contact. An unanswered quiet channel alone provides no end-to-end evidence.
5. To schedule the gateway, set opening and closing times and an IANA time zone. Blank times mean continuous operation while assigned. An earlier closing time spans midnight. Local wall-clock time follows daylight-saving changes. At closing the modem stops, an active session ends, and the radio stays reserved. **Release** or **Switch program** on the desk returns it to another application. Editing the active profile restarts the modem with the saved settings.

## What callers can do

From a compatible caller’s TNC, set your own callsign and matching bandwidth, then issue `CONNECT <your-call> <gateway-call>`. After `CONNECTED`, send these commands as text over the data connection.

| Command | Response |
| --- | --- |
| HELP | Available commands |
| INFO | Operator's station bulletin, or callsign and grid |
| LIST | Ten newest public message numbers and claimed sender calls |
| READ number | Read a public message |
| POST text | Leave one short printable ASCII public message when posting is enabled |
| BYE | Close the ARQ connection |

Callsigns identify what the remote modem reported. The board offers no private mailboxes or sender authentication. The host retains up to 100 public posts and 200 contacts and heard entries per radio. It bounds input lines, requests and reply bytes per connection. A session has a 15-minute operating limit plus a short disconnect interval. The modem keeps encryption off. Outbound connects, a general command shell and arbitrary packet forwarding are outside the built-in host protocol.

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
