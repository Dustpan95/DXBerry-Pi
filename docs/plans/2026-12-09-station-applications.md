# DXBerry station applications and HF networking

**Station application roadmap · 9 December 2026 · baseline v0.6.4**

## Available operating paths

| Operator task | Where to go | Evidence |
| --- | --- | --- |
| Call another Mercury station or join an incoming contact | Mercury Gateway → Station contact | Two native ARM64 modems exchanged keyboard text and the original gateway resumed listening on the same process. Released in v0.6.5. |
| Compose Winlink mail with the radio occupied | Programs → Pat → Winlink Mail | Pat queues mail and retains the mailbox and drafts across station updates. Released in v0.6.6. |
| Send Winlink mail and a file through an assigned Mercury modem | Queue the message in Winlink Mail, then use Station contact on the gateway | A binary attachment arrived in a second native Pat mailbox over a closed Mercury audio link. Released in v0.6.8. An operator must select a compatible peer or RMS. |
| Operate RTTY and receive weatherfax or MFSK pictures | Radio desk → fldigi → Digital operating desk | ARM64 fldigi decoded RTTY reference audio and a weather chart. Received images persist after closing fldigi. Live RTTY quality and squelch readback are in v0.6.8. |
| Operate digital voice | Programs → FreeDV | The native GUI launched on ARM64 and Codec2 recovered 48,000 synchronized speech samples. Released in v0.6.7. |
| Inspect modem assignments | Menu → Modems | The station checks ownership under its radio lock when a free-radio start is requested. The phone browser test covers occupied radios, confirmation and cancellation. |
| Exchange messages across HF packet relays | Programs → HF Relay Messenger → Relay desk | Three native hm-net stations exchanged KISS frames with the middle station providing the only route. A signed destination receipt survived a relay restart. The operating path uses the existing HF packet modem. |

The remaining sections record the original proposal. Use the [current operating desks](../../README.md#operating-desks) for installation, compatibility and operating instructions. The release includes dedicated desks for modem assignments, scheduled mail, experimental HF engines, relay applications and independent receivers.

The isolated ARM64 checks cover a Pat mail attachment between two native XARA modems, Mercury broadcast and directed files, a three-node LinBPQ routed terminal session and two ARDOP modems exchanging a mesh frame. The receiver checks exercise OpenWebRX and SatDump without requiring station hardware. External modem controllers, broadcast reception at a given site and over-the-air performance require appropriate equipment and peers.

An operator should be able to read mail, look at a received weather chart, or prepare a message while the radio continues serving a caller. Opening a page is a local action. The interface should name the radio, frequency and effect on the current service at the point where the operator chooses to listen, call, tune or transmit.

## One radio assignment, several applications

Keep DXBerry’s existing per-radio ownership, CAT, audio and PTT services. Let a background modem hold the radio assignment and let an application request a session through that owner. Use the radio profile for audio routing, transmit drive, keying method and CAT capabilities. A second radio can run its own service, including VHF APRS, independently.

- **Radio Desk** shows the assigned radio, current modem, listening frequency, pending caller, active application and transmit state. A busy radio offers wait or cancel. A queued operation has an expiry and a visible cancellation control.
- **Modems** shows installed engines, external controllers, versions, compatible applications and verified capabilities. A native engine runs under systemd. An external modem uses the operator’s configured endpoint. Each local modem interface stays private to the station.
- **Applications** open from the authenticated web console. Provide touch-friendly views for the frequent tasks and a full desktop or VNC view where the native GUI adds value. An interrupted browser session resumes the same contact. A watchdog bounds actual key-down time independently of the browser.
- **Return policy** belongs to the radio profile. For an incompatible modem change, an operator can choose to resume the former service, keep the new service listening, or release the radio. A completed contact between clients of the same Mercury modem only releases the ARQ session.

Persist profiles, modem settings, macros, received files, mailbox and history across upgrades. Use station-profile values for callsign and locator. Leave unattended calls, beacons and forwarding off on fresh installations. The amateur RF profiles carry cleartext application traffic. Signing a delivery receipt can authenticate it while keeping the message readable.

## Winlink, Mercury and VarAC

| Application | Operating screen | Radio behavior |
|---|---|---|
| Winlink Mail | Inbox, outbox, drafts, attachments, account setup, gateway directory, send and receive history | Keep Pat and the existing mailbox. Allow composition offline. Internet/Telnet uses no radio. An RF exchange explicitly requests the selected radio and modem. Show the gateway’s callsign including SSID, service, dial, bandwidth and published hours. |
| Mercury Station | Gateway, bulletin board, heard stations, keyboard contacts and file transfers | One native Mercury modem and one host responsible for its control and data sockets. That host handles incoming board sessions, outgoing calls and operator takeover of an incoming contact. Pat must get exclusive use of an active mail session through a verified host adapter. Preserve native Mercury and its existing settings for operators who choose the desktop. |
| VarAC | Its existing GUI with a visible DXBerry radio and modem assignment | Keep native XARA HF as the supported VarAC pairing. Starting a listening session reserves the radio. Opening the GUI or closing a browser tab does not change an assignment. |

For Winlink, prioritize Mercury RMS, native ARDOP and AX.25 packet via Dire Wolf or a compatible TNC. Show a Mercury listing under its actual on-air protocol even when the directory groups it under VARA. Add external VARA FM and hardware SCS PACTOR profiles, then admit XARA HF, Kestrel and Shrike for Winlink as each passes an exchange test. Shrike’s upstream PACTOR-III mail records justify testing a sound-card implementation. Its Pat bench uses a serial-framing patch. Validate the packaged combination on ARM64 before advertising it. Besra is another experimental ARDOP engine to evaluate against the native baseline. [Pat configuration](https://github.com/la5nta/pat/blob/v1.0.1/cfg/config.go) · [Mercury RMS guidance](https://github.com/Rhizomatica/mercury/blob/mercuryv2/docs/WINLINK.md) · [Software modem operating evidence](https://github.com/sstjohn/hfmodem/tree/v0.7.1) · [Pat interoperability notes](https://github.com/sstjohn/hfmodem/blob/v0.7.1/docs/HOST-COMPATIBILITY.md)

Mercury Station should distinguish **called**, **connected**, **transferred** and **receipt confirmed**. Preserve the channel meter, schedule, PTT guards, local bulletin board and heard-list history. Add addressed file transfer and separately selected broadcast file transmission with a duration and stop control. Show expected mode and matching requirements for listeners. Mark broadcast reception complete only on the receiver that reconstructed the file. Stage received files for operator download. An RMS mail client, a Mercury bulletin board and an operator-authorized public Winlink RMS are distinct services. [Mercury file broadcast](https://github.com/Rhizomatica/mercury/blob/mercuryv2/docs/BROADCAST-FILE.md)

## RTTY as an operating screen

Build on the existing per-radio fldigi integration and keep its full GUI accessible. The web operating screen should support a complete QSO on a phone or computer.

1. **Tune.** Tap a signal on the waterfall and see both mark and space tones, tuning error, radio dial and sideband. Start with a selectable amateur 45.45-baud, 170-Hz-shift preset. Offer speed, shift, polarity/reverse, AFC, squelch and stop bits. Save named overrides per radio. Read settings back from fldigi so the desktop and web views agree.
2. **Operate.** Keep live receive text, composed text and text handed to the transmitter distinct. Provide editable callsign-aware CQ, answer, report and sign-off macros. Show what a macro will send. Put **Stop TX / Return to RX** within thumb reach. Resume reception after the transmit buffer drains. The primary transmit path is audio FSK through the assigned sound card. Offer direct hardware FSK only for tested keying combinations.
3. **Log.** Select the other station’s callsign from received text, enter reports, and log through the existing station logbook. Preserve overrides for operators who configured fldigi separately. Reopening the page or retrying an upload must not duplicate a QSO.
4. **Monitor bulletins.** Reuse the decoder with a receive-only profile, UTC schedule and timestamped text archive. A government weather station can use a different baud rate, shift and polarity from an amateur QSO. Each preset records its schedule source, published frequency and the dial setting needed by its decoding mode.

Bench acceptance includes recorded mark/space audio, reversed polarity, an interrupted browser during a macro, PTT release after a modem crash, settings after upgrade, and one logged contact after an offline retry. [fldigi RTTY controls](https://github.com/w1hkj/fldigi/blob/master/fldigi_doxygen/user_src_docs/configRTTY.txt)

## Other operating screens and HF reception

| Program or signal | Proposed GUI and starting point |
|---|---|
| Robust Packet | Connected AX.25 terminal, station list and link state. Evaluate Brubru through KISS or AGWPE. Its published evidence includes recorded frames and software loopback. Prove a complete session with an independent implementation before labeling it interoperable. [Brubru](https://github.com/sstjohn/hfmodem/blob/v0.7.1/docs/implementation/robust-packet/station.md) |
| FreeDATA and FreeDV | Use FreeDATA’s messaging client for directed and group text. Use FreeDV’s native voice console with separate radio and operator microphone/speaker selections. Check ARM performance for each offered voice mode. [FreeDATA](https://github.com/DJ2LS/FreeDATA) · [FreeDV](https://freedv.org/) |
| MFSK pictures and weatherfax | An image gallery shared by separate modes. MFSK supports picture exchange with another amateur station. WEFAX receives scheduled charts through ordinary SSB audio. Show the chart as it arrives, preserve the original and allow slant correction. Pilot with the published New Orleans marine schedule. [fldigi](https://github.com/w1hkj/fldigi) · [NWS radiofax](https://www.weather.gov/marine/radiofax) |
| Marine RTTY weather | Receive-only decoder presets and a searchable bulletin archive. Source marine-service profiles from their published schedules and retain the last-checked date. [Deutscher Wetterdienst](https://www.dwd.de/EN/specialusers/shipping/broadcast_en/broadcast_en_node.html) |
| Aircraft HFDL | A feed of decoded stations and messages. Plot a position when the transmission contains one. Provide the HF-capable SDR or recorded I/Q input expected by dumphfdl. [dumphfdl](https://github.com/szpajder/dumphfdl) |
| Digital Radio Mondiale | A waterfall and service selector for digital shortwave broadcasts. Check the receiver passband before offering a service, since a typical DRM signal occupies about 10 kHz. [OpenWebRX DRM](https://github.com/jketterl/openwebrx/wiki/DRM-demodulator-notes) |
| Direct satellite reception | Separate optional SatDump GUI with receiver, antenna and band requirements for each satellite. Some terrestrial HF weatherfax transmissions relay satellite imagery. Identify the actual transmitter in the gallery. [SatDump](https://www.satdump.org/) |

## HF networking that crosses more than one radio hop

The acceptance case is a station in Kansas sending a message to a destination it cannot hear. A third station provides the RF path. Keep internet routing disabled during that test. Display **heard directly**, **reachable via**, **held by relay** and **delivered** according to the evidence each protocol supplies. Keep relay airtime, automatic transmissions, quiet hours and station identity visible to the operator.

| Candidate | Why evaluate it | Evidence or limitation |
|---|---|---|
| **LinBPQ** | NET/ROM routing over compatible HF packet links, a connected terminal and a bulletin board with forwarding partners. A live routed connection and queued BBS mail solve different problems. | Established implementation with routing and mail support. Mercury also documents LinBPQ’s VARA-style modem interface. Validate each link type separately. [LinBPQ](https://github.com/g8bpq/linbpq) · [Mercury host interface](https://github.com/Rhizomatica/mercury/blob/mercuryv2/docs/TNC.md) |
| **Ham Radio Relay Messenger (HRRM)** | GUI with inbox, outbox, relay queue, group messages and forms. Builds routes from active relays and works with fldigi or JS8Call. Strong first candidate for operators who want a ready-made HF mesh application. | MIT-licensed alpha. Its author reports Raspberry Pi operation. Test RF-only three-station delivery and reconnect behavior. [HRRM](https://github.com/gh42lb/HRRM) |
| **hm-net** | Browser-based messaging with a cleartext body and signed custody receipts. Its proposed station model fits Mercury and ARDOP. A relay can hold a message until the next HF path opens. | Apache-licensed experimental project. Its published multi-station performance figures are simulations. A real three-station exchange is a release gate. [hm-net](https://github.com/mashu/hm) · [Modem interfaces](https://github.com/mashu/hm/blob/HEAD/docs/operating/modems.md) |
| **JS8Mail** | Web mailbox and route graph over JS8Call, designed for short messages across weak or intermittent paths. Supports a station holding a message for later collection. | Experimental. Compare custody receipts to actual delivery and verify the upstream distribution terms before bundling. [JS8Mail](https://github.com/snetting/JS8Mail) |
| **ARDOP Mesh Chat** | GUI and background node for peer discovery and hop-by-hop chat over ARDOP. Evaluate with cleartext, RF-only links. | Public source and a local modem test harness. Confirm real-radio interoperability and distribution terms before shipping. [ARDOP Mesh Chat](https://github.com/KD9YQK/ardopmeshchat) |

These are separate networks with different peer software. The application picker should show what another station needs. Local availability remains unknown until the station hears a compatible peer or completes a scheduled test.

## Delivery and release gates

| Milestone | Proof required before release |
|---|---|
| Shared modem ownership, Mercury keyboard and VarAC/XARA | Two independent radios operate concurrently. One radio refuses conflicting sessions. Take over an incoming bulletin-board contact and call out through the same Mercury process. On disconnect, new incoming calls work. Interrupt CAT, audio, a browser and a modem process separately and verify ownership recovery and unkeying. |
| Winlink Mail | Preserve an existing mailbox and account profile. Exchange an actual message in each supported transport. Verify a busy Mercury gateway defers a mail request. Confirm the home frequency and listening service after a successful exchange, timeout or cancelled request. |
| RTTY, WEFAX and receive tools | Decode reference recordings with expected text or charts, run on an ARM64 image, and resume schedules after reboot. Verify mobile and desktop controls, physical input compatibility, and no PTT activity from receive-only jobs. |
| HF networking and experimental modems | Run three isolated nodes with only A↔B and B↔C paths. Interrupt B, recover its queue and check duplicates and receipts. Measure airtime. For direct-transfer modes, use an independent counterpart and compare the complete received payload. Mark physical RF performance separately from simulation or loopback results. |

For each milestone, deliver the GUI, packaged dependencies, operator guide, upgrade test from a populated installation, and fresh-image test together. Keep the existing Mercury desktop, gateway configuration, VarAC/XARA pairing, Pat mailbox and per-radio fldigi settings usable during migration. Trial releases belong on an isolated bench before any installation on an operating station.
