# HF community relay programs

Install the client in **Programs**, assign it to a radio in the radio desk, and open its screen or VNC desktop. Select **Monitor** to start the operator interface and receiver. **Enable RF and open** starts a separate operating session in which the selected application can transmit replies, messages and route announcements. Stop the current session before changing modes. Each client keeps its own message store on the Pi.

| Program | Other station needs | Operating controls |
| --- | --- | --- |
| JS8Mail | JS8Call with the compatible JS8Mail adapter | Monitor the mailbox and see direct or reported routes. In an RF-enabled session use the mailbox to send directed mail or authorize custody. The local JS8Call TCP API and browser are private to the session. Internet route hints are disabled. |
| Ham Radio Relay Messenger | HRRM with the same fldigi waveform and timing | Select a form or message, fill in its destination, and use the native outbox and relay queues. The instance uses the station callsign and radio-specific fldigi audio and CAT. |
| ARDOP Mesh Chat | The matching FEC transport at each station and the upstream mesh protocol | Enter the partner’s callsign with SSID. The desk derives the peer ID using the upstream convention. Use the GUI’s group channel or a directed conversation. The DXBerry adapter frames cleartext mesh records over ARDOP FEC, checks integrity and discards encrypted records. It waits for the modem buffer and busy-channel handling before each transmission. |

These are independent community protocols. An operator looking for local coverage needs a matching peer on the same dial and modem settings. ARDOP mesh frames can be lost during fading. A transmit indication alone gives no delivery confirmation. Use the GUI’s received history at the destination when testing a path.

The installer acquires each client directly from its upstream project at the revision exercised by the release tests. The radio desk retains the underlying JS8Call and fldigi interfaces for operators. [JS8Mail](https://github.com/snetting/JS8Mail) · [HRRM](https://github.com/gh42lb/HRRM) · [ARDOP Mesh Chat](https://github.com/KD9YQK/ardopmeshchat)
