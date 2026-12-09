# Using a modem with Winlink Mail

Open **Programs → Pat → Winlink Mail → Modem settings**. Choose the radio and modem, then save. Stop a running Pat session on that radio before changing its profile. Saving configures the next session. Start Pat from the radio desk and choose its **Send & Receive** control when you are ready to exchange queued messages.

| Selection | What the station uses | Transport in Pat |
| --- | --- | --- |
| XARA HF | The native modem shipped for ARM64, the selected bandwidth and the radio profile’s sound card and PTT | VARA HF |
| ARDOP | DXBerry's local ARDOP modem and the assigned radio | ARDOP |
| HF / VHF packet | A dedicated Dire Wolf instance using the assigned sound card, PTT and 300 or 1200 baud | AX.25 |
| External AGWPE | The configured modem address and zero-based radio port | AX.25 |
| External HF modem / VARA FM | An operator-managed modem with the matching host protocol and its own PTT. The adjacent data port must be reachable. | VARA HF / VARA FM |
| Serial SCS controller | The selected controller's stable USB device and serial speed | PACTOR |
| Kenwood serial TNC | The selected serial device, serial speed and packet rate | AX.25 |

Tune both ends to the appropriate packet channel or published gateway dial. Check channel activity and choose the correct gateway callsign including its SSID. External controllers need their own configuration and a compatible on-air peer. The external HF profile speaks the VARA **host** protocol. Check the actual waveform offered by the remote modem and gateway.

For an already-running Mercury Gateway, use **Exchange via Mercury** in the mailbox. This hands one exchange to the gateway's existing radio owner. For VarAC, continue using its XARA session on the radio desk.

The mailbox, account and drafts are shared. ARDOP retains the existing Pat profile on upgrade. Other modes retain separate native preferences per radio. Winlink Mail supplies the account on startup. The managed profiles start with scheduled connections and incoming listeners off. If an existing Pat installation predates the packet dependency, install **HF APRS / Packet** under Programs to add Dire Wolf. Pat does not require that program to claim the radio. The dedicated packet modem exposes its AGWPE listener on the station's loopback network only.

On the isolated ARM64 bench, two Pat clients exchanged a message and a binary attachment through two native XARA modems using the Linux ALSA loopback sound card. Both mailboxes confirmed delivery. A separate pair of Pat clients passed the same check with Dire Wolf at each packet rate. A public RMS must offer the on-air mode you select.
