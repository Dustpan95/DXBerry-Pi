# Background modems

Open **Menu → Modems** and choose a program and radio. In Programs, **Radio and modem setup** opens Modems with the application already selected. The page shows its current assignment and audio interface, the installed engine versions, and the applications that can use them. Reading the page leaves the dial, PTT and running sessions alone.

| Engine | Use it for |
| --- | --- |
| Mercury HF | Open **Gateway desk** for the board, keyboard ARQ and a Winlink exchange on the existing gateway modem. **Mercury desktop** opens the separate upstream client on its own radio assignment. |
| ARDOP | Use **Winlink Mail** to compose offline. Assign Pat and open its connection screen for an ARDOP exchange with a compatible RMS. |
| ARDOP mesh modem | The private ARDOP instance installed with **ARDOP Mesh Chat** serves the mesh GUI. Its installed version is shown separately from the modem used by Pat. |
| XARA HF | Select **Set up Winlink** on the XARA HF card for native Pat mail, or use **VarAC** for native messaging. The radio’s VarAC profile selects automatic PTT, receive only or an operator-managed modem. The separate XARA monitor is receive only. |
| Dire Wolf | Use **HF APRS and AX.25 packet** to decode frames or operate the packet terminal. With HF Relay Messenger installed, **Relay desk** attaches a signed messaging client to that same TNC. For Winlink, choose **Set up HF packet** or **Set up VHF packet**. |

**Assign and start** is available for free radios with the required interfaces and software. The confirmation names the program and radio. DXBerry checks the saved ownership again under the station lock before starting the session. When another program owns a radio, open its existing console or explicitly change the assignment from **Radio desk**. Installing an engine or its client uses the normal **Programs** page.

The modem version describes the installed engine. The program’s session state appears separately. A stopped program can retain its radio assignment. A disconnected interface is shown against the radio that owns it.
