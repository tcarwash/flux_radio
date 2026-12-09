/* Timed samples and tone events must preserve timebase, format and
 * provenance; no actual RF device needed to validate the contract.
 * SPDX-License-Identifier: MIT */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include "c/common/flux_timed_rx_hal.h"
#include "c/common/flux_tone_gate_hal.h"

typedef struct {
    uint32_t seq;
    uint32_t tick;
    unsigned acquired;
    unsigned released;
} fake_t;
static int open_fake(const void *ctx) {((fake_t *)ctx)->acquired++;return 0;}
static int next_fake(const void *ctx, flux_timed_block_t *out) {
    fake_t *f=(fake_t *)ctx;
    static const int16_t frame[8]={500,-500,800,-800,500,-500,800,-800};
    out->timestamp_us=f->tick;
    out->sequence=f->seq++;
    out->sample_count=8;
    out->data_bytes=16;
    out->flags=FLUX_TIMED_SYNTHETIC|
               (f->seq==2 ? FLUX_TIMED_DISCONTINUITY:0);
    out->reserved[0]=0;out->reserved[1]=0;out->reserved[2]=0;
    out->samples=frame;
    f->tick+=1000; /* 8 kHz/8 samples => 1 ms */
    return 1;
}
static void close_fake(const void *ctx) {((fake_t *)ctx)->released++;}
static int gate_start(const void *ctx,const uint8_t *coef,uint8_t n,
                      unsigned th,unsigned idle,int monitor) {
    (void)ctx;(void)idle;(void)monitor;
    return (coef && n==16 && th==24) ? 0 : -1;
}
static int gate_poll(const void *ctx,uint32_t ms,flux_tone_gate_event_t *ev) {
    (void)ctx;
    ev->monotonic_ms=ms;
    ev->keyed=(uint8_t)((ms / 100u)&1u);
    ev->tone_bin=4;
    ev->quality_flags=FLUX_TIMED_SYNTHETIC|FLUX_TIMED_TIME_UNCERTAIN;
    ev->reserved=0;
    return 0;
}
static void gate_stop(const void *ctx) {(void)ctx;}

int main(void) {
    fake_t f={.seq=0,.tick=UINT32_MAX-500u};
    flux_timed_rx_hal_t rx={
        .ctx=&f,
        .description={FLUX_TIMED_AF_S16,FLUX_CLOCK_SAMPLE_COUNTER,1,0,8000,1},
        .acquire=open_fake,.get=next_fake,.release=close_fake
    };
    assert(flux_timed_available(&rx));
    assert(rx.acquire(rx.ctx)==0);
    flux_timed_block_t a,b;
    assert(rx.get(rx.ctx,&a)==1 && flux_timed_valid_block(&rx.description,&a));
    assert(rx.get(rx.ctx,&b)==1 && flux_timed_valid_block(&rx.description,&b));
    assert(b.timestamp_us-a.timestamp_us==1000u); /* wraps safely */
    assert((b.flags&FLUX_TIMED_DISCONTINUITY)!=0);
    assert(b.sequence==a.sequence+1);
    rx.release(rx.ctx);
    assert(f.acquired==1 && f.released==1);
    b.data_bytes=15;
    assert(!flux_timed_valid_block(&rx.description,&b));
    b.data_bytes=16;b.flags=0x80;
    assert(!flux_timed_valid_block(&rx.description,&b));
    rx.description.kind=FLUX_TIMED_IQ_S16;
    assert(!flux_timed_available(&rx)); /* two channels required */
    rx.description.channels=2; b.flags=0;b.data_bytes=32;
    assert(flux_timed_valid_block(&rx.description,&b));
    rx.description.kind=FLUX_TIMED_IF_1BIT;
    rx.description.channels=1; b.data_bytes=1;
    assert(flux_timed_valid_block(&rx.description,&b));
    rx.description.kind=FLUX_TIMED_TONE_GATE;
    rx.description.clock=FLUX_CLOCK_HOST_POLL_MS;
    rx.description.rate_num=0;rx.description.rate_den=0;
    b.sample_count=1;b.data_bytes=1;
    assert(flux_timed_valid_block(&rx.description,&b));
    rx.description.rate_num=8000;rx.description.rate_den=1;
    assert(!flux_timed_available(&rx)); /* gate events never have PCM rate */
    rx.description.rate_num=0;rx.description.rate_den=0;
    rx.description.clock=FLUX_CLOCK_NONE;
    assert(!flux_timed_available(&rx)); /* no clock == not timed */

    flux_tone_gate_hal_t tone={&f,FLUX_CLOCK_HOST_POLL_MS,
                               gate_start,gate_poll,gate_stop};
    uint8_t coeff[16]={0};
    assert(flux_tone_gate_ready(&tone));
    assert(tone.start(tone.ctx,coeff,16,24,1,0)==0);
    flux_tone_gate_event_t event;
    assert(tone.poll(tone.ctx,100,&event)==0);
    assert(flux_tone_gate_event_valid(&event) && event.keyed==1);
    assert(event.monotonic_ms==100);
    assert(event.quality_flags&FLUX_TIMED_TIME_UNCERTAIN);
    assert(tone.poll(tone.ctx,200,&event)==0 && event.keyed==0);
    event.tone_bin=17;assert(!flux_tone_gate_event_valid(&event));
    tone.stop(tone.ctx);
    puts("timed capture contract: format, wrap, drop, clock and tone gates passed");
    return 0;
}
