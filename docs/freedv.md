# FreeDV digital voice

Install **FreeDV** in Programs. Open **Operator audio** for the radio and plug a separate duplex USB headset into the Pi. Choose the headset and save. A selected device must match its saved USB port and identity at startup. Radio interfaces already registered in DXBerry are excluded. Choose **Monitor only** to view the incoming digital signal without an operator headset.

Assign FreeDV to the transceiver in Radio desk and start it. **Open FreeDV** opens the native console in the browser or the station's VNC session. Select the same FreeDV mode as the other station. Tune the transceiver on its VFO page, press **Start** in FreeDV, and use the native **PTT** control for a voice contact. Transmitting requires a configured radio keying method and the operator microphone. With a CAT-keyed profile, FreeDV sends PTT through DXBerry's existing rigctld instance.

FreeDV's first sound card carries modem audio between FreeDV and the transceiver. Its second sound card carries speech to and from the operator headset. Monitor mode sends decoded speech to a silent virtual speaker and disables CAT PTT. Changing the USB headset requires stopping FreeDV. Each radio has a separate persistent configuration for the native GUI. The browser and VNC provide the controls; speech audio runs at the Pi.
