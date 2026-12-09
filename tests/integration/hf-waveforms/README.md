# Software HF modem qualification

This bench exercises Shrike and Brubru from hfmodem v0.7.1 using sampled audio on an ARM64 Debian system. Brubru encodes an AX.25 UI frame, runs its Robust Packet receiver and compares the full frame at both coding levels. Shrike encodes physical-layer bits across all six PACTOR-III speed levels and recovers every bit with a receiver synchronized to the start of the reference waveform.

The workflow pins the upstream commit, disables networking during the exchange and runs the decoder as an unprivileged user with a read-only filesystem. To reproduce, run the Docker build and test commands from the workflow with the pinned checkout in the `upstream` directory.

A deployed Winlink profile also needs a host-protocol mail exchange, a profile-compatible PTT method and verified radio turn-around timing. The upstream PTC compatibility guide documents a framing patch for some Pat versions. Keep this waveform qualification separate from those acceptance results.

[Workflow](../../../.github/workflows/hf-waveforms.yml) · [Upstream modem source](https://github.com/sstjohn/hfmodem/tree/f6b6cf4e07eac6f5d33b631b94b048847bac3658) · [Host compatibility](https://github.com/sstjohn/hfmodem/blob/v0.7.1/docs/HOST-COMPATIBILITY.md)
