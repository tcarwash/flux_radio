#define RX_MAX_FRAMES 64u
/* Host build of the adapted K6 receive core (c/k6/mod/sotto_rx_core.h plus the
 * module's math/table adaptations). argv: in.bin out.pcm. Writes calls
 * t = 0 .. N + 1 like the reference, 320 samples each. */
#include <stdio.h>
#include "../../../c/fixed/fx.h"
#include "../../../c/fixed/fx_tables.c"
#include "sotto_rx_tabs.h"
#include "sotto_rx_math.inc"
#include "../../../c/k6/mod/sotto_rx_core.h"

const int16_t *fx_cb_fetch(int s, int i, int16_t *buf) {
    (void)buf;
    return fx_cb[s] + i * FX_CBW;
}

static rx_core_t core;
int main(int argc, char **argv) {
    FILE *f = fopen(argv[1], "rb"), *o = fopen(argv[2], "wb");
    unsigned t;
    short out[SOTTO_SAMPLES_PER_FRAME];
    if (!f || !o) return 2;
    core.n = (unsigned)fread(core.frames, 6, RX_MAX_FRAMES, f);
    rx_core_reset(&core);
    for (t = 0; t < core.n + 2; t++) {
        rx_half(&core, t, 0, out, (short *)(void *)core.dec.ws.A);
        memcpy(out + 80, core.dec.ws.A, 80 * sizeof(short));
        fwrite(out, sizeof out[0], SOTTO_SAMPLES_PER_FRAME, o);
        rx_half(&core, t, 1, out, (short *)(void *)core.dec.ws.A);
        memcpy(out + 80, core.dec.ws.A, 80 * sizeof(short));
        fwrite(out, sizeof out[0], SOTTO_SAMPLES_PER_FRAME, o);
    }
    fclose(o);
    return 0;
}
