/* First attended live Sotto TX module. Experimental, not a receiver.
 * Use a dummy load and unplug the programming cable before PTT.
 * Never TX on module entry, and never synthesize RF completion.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 29
#define K6_MODULE_OPT z
#include "../k6_mod.h"
#include "sotto_m0rt.h"
#include "sotto_tx_codec_io.h"
#include "sotto_slim_context.inc"
#include "../../fixed/fx_tables.c"
#include "sotto_live_engine.h"
K6_MODULE_NAME("SOTTO TX");
/* The Cortex-M0 cannot tolerate a 32-bit Sotto encoder pointer at 2 mod 4.
 * Keep this assertion with the live module as its session layout evolves. */
_Static_assert(sizeof(sl_engine_t)%_Alignof(slim_enc_t)==0u,
               "Sotto encoder must follow an aligned live-engine state");
typedef struct{
    const k6_api_t *a;
    slim_enc_t *enc;
    sotto_io_t *io;
    uint32_t last_poll;
} live_ctx_t;
static int encode(void*v,const int16_t*p,uint8_t*f){
    live_ctx_t*c=v;int r=slim_encode10(c->enc,p,f);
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
/* The lean firmware intentionally makes say() a no-op. Keep failures
 * visible on the LCD for a short diagnostic hold before the host clears
 * the module framebuffer. This never keys RF. */
static int error_screen(const k6_api_t*a,int code){
    char txt[6]={'E','=',0,0,0,0};
    unsigned v=code<0?(unsigned)-code:(unsigned)code;
    txt[2]=(char)('0'+(v/10u)%10u);txt[3]=(char)('0'+v%10u);
    a->tx_off();
    a->lcd_text(0,"SOTTO ERROR");a->lcd_text(1,txt);a->lcd_flush();
    uint32_t t=a->ms();
    while(a->ms()-t<4500u&&!a->key_down())a->delay_us(20000u);
    return code;
}
int k6_main(const k6_api_t*a){
    unsigned room=0;
    uint8_t*scratch;
    sl_engine_t*s;slim_enc_t*e;sotto_io_t io;live_ctx_t c;sl_ops_t o;
    uint32_t t0,pressed,last_progress;
    int code=-27;
    uint8_t last_produced;
    int r;
    if(!a||a->level<29||a->abi!=1)return -3;
    scratch=a->scratch(&room);
    if(!scratch||((uintptr_t)scratch&3u)||room<sizeof(*s)+slim_enc_bytes()){return -8;
    }
    s=(sl_engine_t*)scratch;e=(slim_enc_t*)(scratch+sizeof(*s));
    if(a->fd_read(0)!=0x4829||sio_init(&io,a))return -10;
    slim_enc_init(e);e->io=&io;
    c.a=a;c.enc=e;c.io=&io;c.last_poll=0;
    o.encode=encode;o.flush=flush;o.start=start;o.poll=poll;
    o.stop_capture=stop;o.abort=end;o.end=end;
    // First bench build: a stable released PTT followed by a fresh
    // 60-ms press, not a UART transition, is required. The operator
    // must unplug the cable and attach a dummy load.
    a->lcd_text(0,"SOTTO TX BENCH");
    a->lcd_text(1,"HOLD PTT");
    a->lcd_flush();
    t0=a->ms();pressed=0;
    r=a->mic_stream(3,0,0);
    if(r<0)return -4;
    if(r==1){
        a->delay_us(30000);
        if(a->mic_stream(3,0,0)!=1)return -4;
        goto ptt_ready;
    }
    while(a->ms()-t0<30000u){
        r=a->mic_stream(3,0,0);
        if(r<0||a->key_down())return -4;
        if(!r){pressed=1;}
        else if(pressed){
            unsigned i;
            for(i=0;i<12;i++){
                a->delay_us(5000);
                if(a->mic_stream(3,0,0)!=1||a->key_down())break;
            }
            if(i==12)break;
        }
        a->delay_us(5000);
    }
    if(a->ms()-t0>=30000u)return -4;
ptt_ready:
    if(sl_engine_begin(s,a->ticks()|1u,a->ms()))return -11;
    if(a->tx_on(25000u))return error_screen(a,-21);
    if(a->mic_stream(0,&s->mic,sizeof(s->mic))){code=-22;goto fail;}
    t0=a->ms();last_progress=t0;last_produced=0;
    while(a->ms()-t0<20000u){
        r=a->mic_stream(3,0,0);
        if(r<0){code=-23;goto fail;}
        if(a->key_down()){code=-24;goto fail;}
        if(!r&&s->phase==SL_CAPTURE){
            if(sl_engine_release(s,&o,&c)){code=-25;goto fail;}
        }
        if(s->phase==SL_CAPTURE){
            if(s->mic.produced!=last_produced){
                last_produced=s->mic.produced;last_progress=a->ms();
            }else if(a->ms()-last_progress>100u){code=-26;goto fail;}
        }
        if(s->mic.lost){code=-25;goto fail;}
        r=sl_engine_tick(s,&o,&c);
        if(r<0){code=-27;goto fail;}
        if(r==1){return (int)s->tx.encoded;}
        if(s->mic.produced==s->mic.consumed&&!s->pending)a->delay_us(300);
    }
fail:
    stop(&c);end(&c);return error_screen(a,code);
}
