"""Check Shrike and Brubru on audio samples with no radio, device or network access."""
import socket

import numpy as np
from hfmodem.ax25.frame import ui_frame
from hfmodem.brubru import rx, tx
from hfmodem.shrike import modem, spec


def robust_packet():
    payload = b"Packet reference file: 0123456789"
    frame = ui_frame("N0LAB-1", "N0LAB-2", payload)
    for level in (0, 1):
        burst, = tx.transmit([frame], level)
        received = rx.receive(burst.audio, centre=1500)
        assert len(received) == 1 and list(received[0].frames) == [frame]
        print(f"Robust Packet level {level}: recovered the complete AX.25 frame "
              f"from {len(burst.audio)} audio samples.")


def pactor():
    random = np.random.default_rng(2026)
    config = modem.ModConfig()
    for level, profile in spec.SPEED_LEVELS.items():
        bits_per_symbol = profile.bits_per_symbol
        sent = {ch: random.integers(0, 2, 71 * bits_per_symbol, dtype=np.uint8)
                for ch in profile.channels}
        symbols = {ch: modem.differential_encode(bits, bits_per_symbol) for ch, bits in sent.items()}
        audio = modem.modulate_tones(symbols, config)
        received = modem.demodulate_tones(audio, profile.channels, 72, config)
        for ch in profile.channels:
            decoded = modem.differential_decode(received[ch], bits_per_symbol) < 0
            np.testing.assert_array_equal(decoded, sent[ch])
        print(f"PACTOR-III speed level {level}: recovered {sum(map(len, sent.values()))} physical-layer bits.")


if __name__ == "__main__":
    assert {name for _, name in socket.if_nameindex()} == {"lo"}, "Use an isolated network namespace."
    robust_packet()
    pactor()
