/* Sotto-1200 receive core: loss-free streaming over the adapted fixed-point
 * decoder (built by tools/k6_sotto_rx_module.py into sotto_rx_dec.inc and
 * sotto_rx_lr.inc). Shared by the K6 module and the host bit-exactness test.
 * SPDX-License-Identifier: MIT */
#ifndef SOTTO_RX_CORE_H
#define SOTTO_RX_CORE_H
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#define calloc(n, s) ((void *)0)
#define free(p) ((void)0)
#include "sotto_rx_dec.inc"
#include "sotto_rx_lr.inc"
#undef calloc
#undef free

#ifndef RX_MAX_FRAMES
#define RX_MAX_FRAMES 32u
#endif

typedef struct {
    const void *api;
    uint32_t fault;
    struct sotto_dec dec;
    fx_fparams_t a, an;
    unsigned n;
    uint8_t frames[RX_MAX_FRAMES][SOTTO_BYTES_PER_FRAME];
} rx_core_t;

static void rx_core_reset(rx_core_t *c) {
    memset(&c->dec, 0, sizeof c->dec);
    c->dec.seed = 1;
    memset(&c->a, 0, sizeof c->a);
    memset(&c->an, 0, sizeof c->an);
}

/* One 20 ms half of call t = 0 .. n+1 (320 samples per call). Same
 * arithmetic as sotto_lr_decode_half() for good == 1 on every superframe:
 * superframe s = t - 2 is B(s) then A(s + 1); the call after the last
 * superframe flushes the core. out0 receives the first 80 samples and out1
 * the second 80 samples (out1 may alias c->dec.ws.A, which is dead when written). */
static void rx_half(rx_core_t *c, unsigned t, int half, short *out0, short *out1) {
    int s = (int)t - 2, u = s + 1, have_u = u >= 0 && u < (int)c->n;
    if (!half) {
        lr_fields_t f;
        if (have_u) {
            lr_unpack(c->frames[u], &f);
            a_params(&f, &c->an);
        }
        if (s >= 0) {
            lr_params_t *b = (lr_params_t *)(void *)c->dec.ws.A;
            lr_unpack(c->frames[s], &f);
            b_frame(&c->a, have_u ? &c->an : &c->a, &f, b);
            rx_dec_frame(&c->dec, b, out0, out1);
        } else {
            memset(out0, 0, NSAMP * sizeof(short));
            memset(out1, 0, NSAMP * sizeof(short));
        }
    } else if (have_u) {
        rx_dec_frame(&c->dec, &c->an, out0, out1);
        c->a = c->an;
        if (s < 0) {
            memset(out0, 0, NSAMP * sizeof(short));
            memset(out1, 0, NSAMP * sizeof(short));
        }
    } else if (s >= 0) {
        rx_dec_flush(&c->dec, out0, out1);
    } else {
        memset(out0, 0, NSAMP * sizeof(short));
        memset(out1, 0, NSAMP * sizeof(short));
    }
}
#endif
