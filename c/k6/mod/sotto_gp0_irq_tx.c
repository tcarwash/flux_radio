/* First attended live Sotto TX module. Experimental, not a receiver.
 * Use a dummy load and unplug the programming cable before PTT.
 * Never TX on module entry, and never synthesize RF completion.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 30
#define K6_MODULE_OPT z
/* The 25s guarded TX lease starts before the 800ms ADC bias settle.
 * Stop capture at 20s and permit 3.5s extra for the final Sotto codec and
 * FDV1 END frame. Never expand the existing 25s lease/watchdog boundary. */
#define SOTTO_GP0_CAPTURE_LIMIT_MS 20000u
#define SOTTO_GP0_DRAIN_LIMIT_MS 23500u
#if SOTTO_GP0_DRAIN_LIMIT_MS <= SOTTO_GP0_CAPTURE_LIMIT_MS || \
    SOTTO_GP0_DRAIN_LIMIT_MS > 23900u
#error "Bounded Sotto voice drain must fit the existing 25s transmitter lease"
#endif
/* Experimental opt-in analog gain: default code0 preserves original route.
 * Requires host API30 PGA capability (0x4750), exact REG18 readback and
 * teardown restore. Not enabled in standard module builds. */
#ifndef SOTTO_GP0_PGA_CODE
#define SOTTO_GP0_PGA_CODE 0
#endif
#if SOTTO_GP0_PGA_CODE != 0 && SOTTO_GP0_PGA_CODE != 8 && \
    SOTTO_GP0_PGA_CODE != 9 && SOTTO_GP0_PGA_CODE != 10 && \
    SOTTO_GP0_PGA_CODE != 11 && SOTTO_GP0_PGA_CODE != 12 && \
    !(defined(SOTTO_GP0_GATE) && SOTTO_GP0_PGA_CODE == 31)
#error "Only physically bounded GP0 PGA codes 0,8,9,10,11,12 are accepted"
#endif
#include "../k6_mod.h"
#include "sotto_m0rt.h"
#include "sotto_tx_codec_io.h"
#include "sotto_slim_context.inc"
#include "../../fixed/fx_tables.c"
#include "sotto_live_engine.h"
#if defined(SOTTO_GP0_AGC) && defined(SOTTO_GP0_WIENER_FIR)
#error "AGC+Wiener must be profiled together before enabling"
#endif
#ifdef SOTTO_GP0_AGC
#include "sotto_gp0_agc.h"
#endif
#ifdef SOTTO_GP0_WIENER_FIR
#include "sotto_gp0_wiener_fir_q15.h"
#endif
/* SOTTO_GP0_GATE: the host counts the mic's stream in hardware (K6_SOTTO_GP0_GATE=1), gain in 1/256.
 * SOTTO_BENCH_MS: no PTT, one over of that length started from the cable. Dummy load only. */
#ifdef SOTTO_GP0_GATE
#ifndef SOTTO_GATE_GAIN
#define SOTTO_GATE_GAIN 256u
#endif
#define SOTTO_MIC_ARG SOTTO_GATE_GAIN
#define SOTTO_SETTLE_US 200000u
#else
#define SOTTO_MIC_ARG 87260u
#define SOTTO_SETTLE_US 800000u
#endif
#ifdef SOTTO_BENCH_MS
/* A failed bench over returns -(line * 100 + the host's error), and doesn't hold the screen. */
#define FAIL(text,why) do{r=(why);bench_fail=__LINE__*100-(r<0&&r>-100?r:0);goto fail;}while(0)
#define PTT(a) 1
#define SOTTO_TALK_MS SOTTO_BENCH_MS
#else
#define FAIL(text,why) do{r=(why);error=text;goto fail;}while(0)
#define PTT(a) (a)->mic_stream(3,0,0)
#define SOTTO_TALK_MS SOTTO_GP0_CAPTURE_LIMIT_MS
#endif
#ifdef SOTTO_GP0_WIENER_FIR
K6_MODULE_NAME("SOTTO FIR");
#elif defined(SOTTO_GP0_GATE)
K6_MODULE_NAME("SOTTO");
#else
K6_MODULE_NAME("SOTTO GP0");
#endif
/* The expanded 14,976-byte arena leaves 4,120 bytes after the module
 * image and host callback-stack reserve. Keep the engine+codec requirement
 * bounded at 4,080 bytes; this is a compile-time guard, not a runtime guess. */
typedef char sotto_gp0_scratch_budget_check[
    (sizeof(sl_engine_t)+sizeof(slim_enc_t)<=4080u)?1:-1];
typedef struct{
    const k6_api_t *a;
    slim_enc_t *enc;
    sotto_io_t *io;
    uint32_t last_poll;
#ifdef SOTTO_GP0_AGC
    gp0_agc_t agc;
#endif
#ifdef SOTTO_GP0_WIENER_FIR
    gp0_wiener_fir_state_t fir;
#endif
} live_ctx_t;
static int encode(void*v,const int16_t*p,uint8_t*f){
    live_ctx_t*c=v;
#ifdef SOTTO_GP0_WIENER_FIR
    /* sl_engine_tick owns this consumed ring block until encode returns;
     * filter it in place to avoid a second 80-sample stack buffer. */
    gp0_wiener_fir_q15_block(&c->fir,(int16_t*)p,SL_PCM_SAMPLES);
#endif
#ifdef SOTTO_GP0_AGC
    /* Only the foreground-owned consumed ring block is modified. */
    gp0_agc_block(&c->agc,(int16_t*)p);
#endif
    int r=slim_encode10(c->enc,p,f);
    return c->io->fault?-1:r;
}
static int flush(void*v,uint8_t*f){
    live_ctx_t*c=v;int r=slim_flush(c->enc,f);
    return c->io->fault?-1:r;
}
static int start(void*v,const uint16_t*p){
    live_ctx_t*c=v;return c->a->fsk_async(0,p,33);
}
static int poll(void*v){
    live_ctx_t*c=v;uint32_t n=c->a->ms();
    if(n-c->last_poll<5)return 0;
    c->last_poll=n;return c->a->fsk_async(1,0,0);
}
static void stop(void*v){
    live_ctx_t*c=v;c->a->mic_stream(1,0,0);
}
static void end(void*v){
    live_ctx_t*c=v;c->a->tx_off();
}
int k6_main(const k6_api_t*a){
    unsigned room=0;
    uint8_t*scratch;
    sl_engine_t*s;slim_enc_t*e;sotto_io_t io;live_ctx_t c;sl_ops_t o;
    uint32_t t0,pressed,last_progress,elapsed;
    uint8_t last_produced;
    int r;
#ifdef SOTTO_BENCH_MS
    int bench_fail=0;
#else
    const char *error;
#endif
    if(!a||a->level<30||a->abi!=1)return -3;
    scratch=a->scratch(&room);
    if(!scratch||((uintptr_t)scratch&3u)||room<sizeof(*s)+slim_enc_bytes()){
        a->say("SOTTO no RAM");return -8;
    }
    s=(sl_engine_t*)scratch;e=(slim_enc_t*)(scratch+sizeof(*s));
    /* 0x4829 (FD6818B) or 0x4819 (Orange), in few bytes; the host checks for its exact chip. */
    if((a->fd_read(0)|0x30)!=0x4839||sio_init(&io,a)){
        a->say("SOTTO MIC codec");
        return -10;
    }
    slim_enc_init(e);e->io=&io;
    c.a=a;c.enc=e;c.io=&io;c.last_poll=0;
#ifdef SOTTO_GP0_AGC
    gp0_agc_init(&c.agc);
#endif
#ifdef SOTTO_GP0_WIENER_FIR
    for(pressed=0;pressed<sizeof(c.fir.history)/sizeof(c.fir.history[0]);pressed++)
        c.fir.history[pressed]=0;
    c.fir.pos=0;
#endif
    o.encode=encode;o.flush=flush;o.start=start;o.poll=poll;
    o.stop_capture=stop;o.abort=end;o.end=end;
    // First bench build: a stable released PTT followed by a fresh
    // 60-ms press, not a UART transition, is required. The operator
    // must unplug the cable and attach a dummy load.
    a->lcd_text(0,"SOTTO GP0 / TX");
    a->lcd_flush();
    /* The mode-owned UI redraws separately; avoid synchronous LCD SPI from TX. */
    /* Both an already-held PTT and a new press must stay asserted for
     * 60 ms. Reject UART ownership or other keypad input immediately. */
    t0=a->ms();
    while(a->ms()-t0<30000u){
        r=PTT(a);
        /* MENU, which started this, is still down here: don't quit for a key. */
        if(r<0)return -4;
        if(r){
            for(pressed=0;pressed<12u;pressed++){
                a->delay_us(5000);
                if(PTT(a)!=1||a->key_down())break;
            }
            if(pressed==12u)goto ptt_ready;
        }else a->delay_us(5000);
    }
    return -4;
ptt_ready:
    if(sl_engine_begin(s,a->ticks()|1u,a->ms()))return -11;
    if(a->tx_on(25000u))return -5;
#if SOTTO_GP0_PGA_CODE != 0
    /* Refuse older hosts rather than silently treating unchanged gain as a
     * successful experiment. Host will restore the exact REG18 on stop. */
    if(a->mic_stream(11,0,0)!=0x4750)FAIL("PGA HOST FAIL",0);
    r=a->mic_stream(7,0,SOTTO_GP0_PGA_CODE);
    if(r)FAIL("PGA ROUTE FAIL",r);
#else
    if(a->mic_stream(7,0,0))FAIL("GP0 OTHER",0);
#endif
    /* Physical GP0 tone tests needed 800ms after the RFIC MICIN ADC was
     * enabled to settle its bias. Do this BEFORE DMA starts, and ensure
     * PTT is still held: no RF is emitted while waiting. */
    a->delay_us(SOTTO_SETTLE_US);
    if(PTT(a)<0)FAIL("GP0 OTHER",0);
    r=a->mic_stream(8,(uint8_t*)&s->mic,SOTTO_MIC_ARG);
    if(r)FAIL("GP0 START FAIL",r);
    t0=a->ms();last_progress=t0;last_produced=0;
    while((elapsed=a->ms()-t0)<SOTTO_GP0_DRAIN_LIMIT_MS){
        r=PTT(a);
        /* RF near the radio can fake one reading of the PTT line or the keypad. */
        if(!r){a->delay_us(2000);r=PTT(a);}
        if(r<0)FAIL("GP0 OTHER",0);
        /* A held PTT cannot extend capture past 20s; completed codec
         * and packet data may continue draining until the bounded TX tail. */
        if(s->phase==SL_CAPTURE && (!r||elapsed>=SOTTO_TALK_MS)){
            if(sl_engine_release(s,&o,&c))FAIL("GP0 OTHER",0);
        }
        if(s->phase==SL_CAPTURE){
            if(s->mic.produced!=last_produced){
                last_produced=s->mic.produced;last_progress=a->ms();
            }else if(a->ms()-last_progress>100u)FAIL("GP0 STALL",0);
        }
        r=sl_engine_tick(s,&o,&c);
        if(r<0)FAIL("GP0 ENGINE",r);
        if(r==1)return (int)s->tx.encoded;
        if(s->mic.produced==s->mic.consumed&&!s->pending)a->delay_us(300);
    }
    FAIL("GP0 DRAIN TIMEOUT",0);
fail:
    stop(&c);end(&c);
#ifdef SOTTO_BENCH_MS
    return -bench_fail;
#else
    a->lcd_text(0,error);a->lcd_flush();a->delay_us(2500000u);return -12;
#endif
}
