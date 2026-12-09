# Mercury station files

Open **Station files** on the Mercury Gateway page. Stage a file up to 16 KiB. Staging keeps the file on the station. The radio stays available to incoming callers.

**Addressed transfer.** Make or join a keyboard contact with another DXBerry gateway. The recipient must select **Accept addressed files from callers**. Select the staged file and **Offer to connected station**. The sender reports delivery after the recipient stores the file and returns the SHA-256 digest. The Mercury ARQ stream carries the DXBF1 offer, data and receipt. For a station running Winlink software, use peer mail with an attachment instead.

**Broadcast.** Both ends need Mercury DATAC3 and the same dial and sideband. The file uses the upstream RaptorQ broadcast format. Choose an operator time limit and **Transmit broadcast**. The gateway requires an idle confirmed home dial, busy detection and an affirmative clear-channel reading. It submits one modem frame at a time. The receiver reconstructs the file and lists it under **Received**. The sender cannot count listeners. Stop interrupts future frames; a frame already on air may finish. A connection or overdue key-release indication stops the pass.

The receive shelf holds 64 files or 512 KiB. Download or remove files from the authenticated console. Each radio has a separate persistent shelf. Incoming addressed files require opt-in. Source for the packaged broadcast codec is included beside the library under the station share directory.
