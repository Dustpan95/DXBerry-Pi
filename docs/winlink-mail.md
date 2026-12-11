# Winlink Mail

Install **Pat (Winlink)** in Programs, then choose **Winlink Mail**. The page opens the mailbox belonging to the callsign configured in Pat. On a fresh installation the station profile supplies the initial callsign. Reading folders and queueing a message work while another application owns the radio and while the rig is off.

Choose **Compose**, enter a callsign or email address, write the message and press **Queue in outbox**. **Save draft** keeps unfinished mail on the station for the next browser or phone. A second window cannot overwrite a newer saved draft. DXBerry uses the installed Pat client to build the Winlink message. A successful queue returns the message ID. The message remains in the existing Pat outbox until an exchange succeeds. Retrying the same submission after a delayed response returns the original ID. Open Inbox, Sent, Archive or Outbox to preview mail. Open **Delivery options and attachment → Attach a file** to include a file of up to 512 KiB. The Pi verifies the SHA-256 checksum before attaching it to the persistent draft. Select **Direct to peer station** to offer it only to the addressed peer. Open a received message and select **Download** to save its attachment. Native Pat also supports forms and larger transfers.

Choose **Send & receive** when you are ready to deliver queued messages. **Internet** exchanges mail through Winlink CMS. **Find a gateway** searches the saved RMS directory. **Use this listing** puts the callsign, mode and dial beside the radio setup. **Radio** shows the current owner and offers the actions available for that radio. After an exchange, choose **Mailbox** and check Sent and Inbox. [Radio setup and connection steps](winlink-modems.md)

## On a phone

<img src="screenshots/winlink-phone.png" width="280" alt="Winlink delivery choices on a phone, with Internet, Radio and Find a gateway"> <img src="screenshots/winlink-radio.png" width="280" alt="A free radio with a saved ARDOP modem and an explicit Assign radio and start Pat button">
