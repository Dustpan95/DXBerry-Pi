# Experimental HF modem desk

Install **Experimental HF modem desk** under Programs, then select it on a radio in Radio desk. It uses the radio’s existing sound session and local CAT endpoint. Opening the operating desk creates no connection or keying request. Choose **Bench test** to exercise the selected modem locally.

| Engine | Peer software or modem | Exchange |
| --- | --- | --- |
| Shrike | PACTOR-III-compatible station | Addressed Winlink mail using an included Pat build with the upstream PTC serial framing fixes |
| Kestrel | Compatible VARA HF station | Addressed Winlink mail |
| Besra | Compatible ARDOP station | Addressed Winlink mail |
| Brubru | Another Robust Packet station | Plain AX.25 text using the selected destination and Robust Packet modem |

Set the published **channel center** in Hz. The software derives the USB dial 1,500 Hz lower. Enter the actual radio power and the peer's bandwidth for the selected mode. **Listen** starts the modem in receive mode. **Exchange / enable packet TX** requires the managed PTT route, the applicable transmit profile and explicit confirmation of startup keying. The upstream profile currently implements US Part 97 license classes. An operator elsewhere can use the bench and receive controls. Station files start with automatic calling and answering off.

For mail, configure the same call and secure login in Winlink Mail. Queue messages there, enter the gateway call in the modem desk and start the exchange. A concurrent Pat exchange holds the mailbox lock. Robust Packet text is an AX.25 UI frame and carries no destination delivery receipt. Use **Stop** to terminate the modem, release PTT and return to the desk before selecting another engine.

Engine performance, radio keying latency and partner interoperability depend on the installed hardware. The ARM64 package test opens the graphical console and exercises all four engines with the network isolated. A modulation loopback or an offline mail rehearsal does not establish an over-the-air contact.
