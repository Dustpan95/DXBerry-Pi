# Queued assignments and scheduled mail

Choose a radio under **Modems**, then open **Assignment queue and mail schedule**. A queued application starts after the former screen session stops or the receiver is released. The station records the assignment generation under its existing radio lock. An intervening assignment takes precedence. A running caller, a transmitting application, and a station owned by an active APRS service keep their current assignment. Clear a request to cancel its remaining actions.

Choose how long to wait and what happens after the queued program stops. **Keep** leaves it assigned, **Release** frees the radio, and **Start the former program again** restores the program that owned the radio when you queued the operation. Operator application settings and mail remain with their original profiles. An uncertain transition after loss of power is shown for review.

Use **Daily Winlink exchange** to select a local time, IANA time zone and opportunity window. Internet/Telnet uses the existing Pat account and mailbox. A Mercury peer or RMS exchange uses the running gateway's configured dial, bandwidth, channel detector, CAT and PTT safeguards. The operation waits for a clear channel and defers to incoming or active sessions. A given local date can submit at most one exchange, including across a reboot or repeated daylight-saving hour. A call submission does not confirm delivery. Check Winlink Mail and Mercury Station for the exchange outcome.

Scheduling is off on a fresh image. Enabling an RF schedule authorizes unattended addressed calls. Choose an appropriate peer, frequency and operating schedule for your jurisdiction. Disabling it retains its settings.
