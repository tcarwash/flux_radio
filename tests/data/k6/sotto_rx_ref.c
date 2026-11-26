/* Host reference: the unmodified pinned Sotto-1200 decoder. argv: in.bin out.pcm.
 * in.bin is N 6-byte superframes; out.pcm every 320-sample call (N + 2 calls). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../../../c/sotto.h"

int main(int argc, char **argv) {
    FILE *f = fopen(argv[1], "rb"), *o = fopen(argv[2], "wb");
    unsigned char in[6];
    short out[SOTTO_LR_SAMPLES_PER_FRAME];
    struct sotto_lr_dec *d = sotto_lr_dec_create();
    if (!f || !o || !d) return 2;
    while (fread(in, 1, 6, f) == 6) {
        sotto_lr_decode(d, in, 1, out);
        fwrite(out, sizeof out[0], SOTTO_LR_SAMPLES_PER_FRAME, o);
    }
    for (;;) {
        if (!sotto_lr_dec_flush(d, out)) break;
        fwrite(out, sizeof out[0], SOTTO_LR_SAMPLES_PER_FRAME, o);
    }
    fclose(o);
    return 0;
}
