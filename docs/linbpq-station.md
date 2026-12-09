# LinBPQ packet terminal and bulletin board

Install **LinBPQ packet node** in Programs and assign it a radio with audio and PTT. Open it from the radio desk. Choose your node and bulletin board callsigns and a short node alias. A fixed neighbor is optional. Select 300 baud for a matching HF packet station or 1200 for a matching VHF packet station.

**Open local node** starts LinBPQ and signs the local terminal in to the node. Enter **BBS** to open your bulletin board, **?** for commands, **LB** to list bulletins, **SB** followed by a bulletin destination to post, or **SP** followed by a callsign for personal mail. Finish a message with **/EX** on its own line. The generated node configuration is separate from the LinBPQ mail database and operator preferences.

**Enable RF** connects the node to the assigned radio through its private Dire Wolf KISS connection. Incoming callers can then receive replies. **NODES**, **ROUTES** and **MHEARD** display learned destinations, neighbors and direct reception. From the node terminal use **C** followed by a learned destination to open a routed session. Announcing routes on a timer requires the operator's checkbox. Disable RF to keep using the local board. This integration starts with the LinBPQ CMS bridge disabled. RMS operation requires service authorization and a separately configured gateway.
