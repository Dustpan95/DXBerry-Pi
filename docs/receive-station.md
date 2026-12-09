# HF broadcast and satellite reception

Install **HF spectrum receiver** or **SatDump satellite decoder** under Programs. Open **Receiver settings** to start the relevant service and choose whether it should run on boot. Each uses its own receiver and can operate while an HF transceiver handles a Mercury contact. Assign separate SDRs when using both services simultaneously.

Dream uses the Debian FDK AAC decoder. On Debian main-only images the receiver installer retrieves that single dependency through Debian’s signed non-free package index.

## HFDL and Digital Radio Mondiale

1. Set an OpenWebRX administrator password in Receiver settings. Start the receiver, open it, sign in as **admin**, and use **Settings → SDR devices** to add an HF-capable device or remote RTL-TCP source. Set the actual sampling rate, frequency range and gain for that receiver.
2. For aeronautical HFDL, select a ground station frequency within the configured passband, choose **HFDL**, and watch decoded messages. Aircraft positions appear on the map when present in received frames. Reception depends on propagation and service activity.
3. For DRM, center the receiver on a published shortwave broadcast, select **DRM**, then choose the available service. The decoder needs the entire transmitted channel. A narrow transceiver SSB audio feed clips a typical 10 kHz DRM signal.

For a recorded HFDL channel, choose **Aeronautical HFDL** in **Recorded I/Q**. Upload a raw complex I/Q file up to 64 MiB. Enter its format, original sample rate and center frequency, then enter the HFDL channel in kHz. **Decode recording** opens the received messages and offers a JSON Lines download. Four recordings per receiver can be retained. Delete an old recording from this page to make room.

## Satellite live or recorded passes

Start the satellite desktop. In SatDump choose **Recorder** for live SDR reception, or **Offline processing** for existing I/Q. Match satellite, pipeline, sample format and rate to the actual source. Save resulting products in the desktop home directory. The persistent directory on the Pi is `/var/lib/dxberry-satellite`. In **Recorded I/Q**, choose **SatDump satellite desktop** and upload the recording. The page gives its exact location inside the desktop. A recorded pass can be up to 512 MiB; select the same file in the same browser tab to resume an interrupted upload. An SSB station audio file and an I/Q recording have different formats.

Direct satellite downlinks need the antenna and SDR for the published downlink band. Weatherfax charts transmitted on HF are also available through fldigi in the Digital operating desk. Neither receiver requires a transceiver assignment. Both browser interfaces use the station certificate and login. The satellite desktop keeps its VNC socket private.

The ARM64 decoder test uploads a published eight-second Riverhead ground-station recording and checks the decoded station ID and TDMA frame index. The original recording is from sigidwiki under CC BY-SA. The test uses the resampled I/Q excerpt maintained by airframesio; the recording is downloaded only for testing. [Recording and attribution](https://github.com/airframesio/xng/tree/0360dc65936b69562b9331a19337d4433de546af/crates/xng-mode-hfdl/tests/data)
