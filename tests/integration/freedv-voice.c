/* Exercise the same public Codec2 API as the desktop using a closed audio path. */
#include <codec2/freedv_api.h>
#include <stdio.h>
#include <stdlib.h>

int main(void) {
    struct freedv *tx = freedv_open(FREEDV_MODE_1600);
    struct freedv *rx = freedv_open(FREEDV_MODE_1600);
    if (!tx || !rx) return 1;
    const int speech = freedv_get_n_speech_samples(tx);
    const int modem = freedv_get_n_nom_modem_samples(tx);
    const int frames = 160;
    short *wave = calloc((size_t)frames * modem, sizeof(*wave));
    short input[speech], output[freedv_get_n_max_speech_samples(rx)];
    int samples = 0, peak = 0;
    if (!wave) return 1;
    for (int frame = 0; frame < frames; frame++) {
        for (int i = 0; i < speech; i++)
            input[i] = ((i + frame * speech) % (19 + frame / 40)) * 600 - 5500;
        freedv_tx(tx, wave + frame * modem, input);
    }
    for (int offset = 0; offset < frames * modem;) {
        int need = freedv_nin(rx);
        if (need <= 0 || offset + need > frames * modem) break;
        int count = freedv_rx(rx, output, wave + offset);
        if (freedv_get_sync(rx)) {
            samples += count;
            for (int i = 0; i < count; i++)
                if (abs(output[i]) > peak) peak = abs(output[i]);
        }
        offset += need;
    }
    free(wave);
    freedv_close(tx);
    freedv_close(rx);
    printf("FreeDV 1600 decoded %d synchronized speech samples, peak %d.\n", samples, peak);
    return samples > 16000 && peak > 100 ? 0 : 1;
}
