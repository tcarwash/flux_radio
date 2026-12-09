/* Flux timed receive acquisition: source-level, target-agnostic contract.
 *
 * A sample block is NOT proof of RF signal provenance. Never treat
 * timestamps from polling, DMA estimates and disciplined clocks as equal.
 * Synthetically generated test blocks must advertise SYNTHETIC.
 *
 * A provider may offer tone-gate events without offering PCM, IF or IQ.
 * RF speaker monitoring alone is NOT an audio sample provider.
 * No signed loader ABI change, allocator, TX path or MCU register access.
 * SPDX-License-Identifier: MIT
 */
#ifndef FLUX_TIMED_RX_HAL_H
#define FLUX_TIMED_RX_HAL_H
#include <stdint.h>

enum flux_timed_kind {
    FLUX_TIMED_TONE_GATE = 1,    /* one mark/space and optional tone index */
    FLUX_TIMED_AF_S16 = 2,       /* signed 16-bit mono AF, host/endian LE */
    FLUX_TIMED_IF_1BIT = 3,      /* packed 1-bit IF, documented bit order */
    FLUX_TIMED_IQ_S16 = 4        /* interleaved I/Q signed 16-bit pairs */
};
enum flux_timed_clock {
    FLUX_CLOCK_NONE = 0,
    FLUX_CLOCK_HOST_POLL_MS = 1, /* host clock at poll, not ADC clock */
    FLUX_CLOCK_ESTIMATED = 2,    /* hardware transfer rate estimated */
    FLUX_CLOCK_SAMPLE_COUNTER = 3,
    FLUX_CLOCK_DISCIPLINED = 4
};
enum flux_timed_flags {
    FLUX_TIMED_DISCONTINUITY = 1u << 0,
    FLUX_TIMED_OVERRUN = 1u << 1,
    FLUX_TIMED_SYNTHETIC = 1u << 2,
    FLUX_TIMED_TIME_UNCERTAIN = 1u << 3
};
enum flux_timed_error {
    FLUX_TIMED_E_UNSUPPORTED = -20,
    FLUX_TIMED_E_BUSY = -21,
    FLUX_TIMED_E_GAP = -22,
    FLUX_TIMED_E_INVALID = -23
};

/* rate_num/rate_den rational samples/sec. TONE_GATE uses 0/0: input
 * transitions are asynchronous and MUST NOT be advertised as PCM rate.
 * sample_count counts points (1 for a gate event, complex IQ pairs for
 * IQ); data_bytes constrains the caller's buffer. For IF_1BIT each bit
 * is one sample, with the first sample in the MSB. Monotonic capture
 * timestamp_us wraps after 71 minutes; consumers use modular deltas.
 */
typedef struct flux_timed_desc {
    uint8_t kind;
    uint8_t clock;
    uint8_t channels;  /* 1 for AF/tone/IF, 2 for IQ */
    uint8_t reserved;  /* must be zero */
    uint32_t rate_num;
    uint32_t rate_den;
} flux_timed_desc_t;
typedef struct flux_timed_block {
    uint32_t timestamp_us;
    uint32_t sequence;
    uint16_t sample_count;
    uint16_t data_bytes;
    uint8_t flags;
    uint8_t reserved[3];
    const void *samples;
} flux_timed_block_t;

/* Opaque negotiated backend; get() is non-blocking unless documented.
 * A backend owns acquire/release, timing, overrun and buffer lifetime.
 * This common header only supplies a conservative validity gate.
 * Do not fabricate a backend for an unsupported radio.
 */
typedef struct flux_timed_rx_hal {
    const void *ctx;
    flux_timed_desc_t description;
    int (*acquire)(const void *ctx);
    int (*get)(const void *ctx, flux_timed_block_t *out);
    void (*release)(const void *ctx);
} flux_timed_rx_hal_t;

static inline int flux_timed_valid_desc(const flux_timed_desc_t *d) {
    if(!d || d->reserved || d->clock==FLUX_CLOCK_NONE ||
       d->clock>FLUX_CLOCK_DISCIPLINED) return 0;
    if(d->kind==FLUX_TIMED_TONE_GATE) {
        return d->channels==1 && d->rate_num==0 && d->rate_den==0;
    }
    if(d->kind!=FLUX_TIMED_AF_S16 && d->kind!=FLUX_TIMED_IF_1BIT &&
       d->kind!=FLUX_TIMED_IQ_S16) return 0;
    if(!d->rate_num || !d->rate_den ||
       d->rate_num/d->rate_den==0 ||
       d->rate_num/d->rate_den>20000000u) return 0;
    if(d->kind==FLUX_TIMED_IQ_S16)return d->channels==2;
    return d->channels==1;
}
static inline int flux_timed_valid_block(const flux_timed_desc_t *d,
                                          const flux_timed_block_t *b) {
    if(!flux_timed_valid_desc(d)||!b||!b->samples || !b->sample_count ||
       b->reserved[0] || b->reserved[1] || b->reserved[2] ||
       (b->flags & ~(FLUX_TIMED_DISCONTINUITY|FLUX_TIMED_OVERRUN|
                     FLUX_TIMED_SYNTHETIC|FLUX_TIMED_TIME_UNCERTAIN)))
        return 0;
    uint32_t bytes;
    if(d->kind==FLUX_TIMED_TONE_GATE)
        bytes=b->sample_count; /* gate bytes: 0=space, 1=mark */
    else if(d->kind==FLUX_TIMED_IF_1BIT)
        bytes=((uint32_t)b->sample_count+7u)/8u;
    else
        bytes=(uint32_t)b->sample_count*(d->kind==FLUX_TIMED_IQ_S16 ? 4u : 2u);
    return bytes==b->data_bytes;
}
static inline int flux_timed_available(const flux_timed_rx_hal_t *source) {
    return source && source->ctx && flux_timed_valid_desc(&source->description) &&
           source->acquire && source->get && source->release;
}
#endif
