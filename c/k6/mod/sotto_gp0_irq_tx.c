/* Attended live Sotto TX module with GP0 DMA1 CH1 IRQ9 microphone producer.
 * Supports both host API30 mic_stream(op=8) and in-module GP0 DMA IRQ9
 * fallback on verified API30/31 host firmware (build b6a3df0d360d3110).
 * Use a dummy load and unplug the programming cable before PTT.
 * Never TX on module entry, and never synthesize RF completion.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 30
#define K6_MODULE_OPT z
#include "../k6_mod.h"
#include "sotto_m0rt.h"
#include "sotto_tx_codec_io.h"
#include "sotto_slim_context.inc"
#include "../../fixed/fx_tables.c"
#include "sotto_live_engine.h"
K6_MODULE_NAME("SOTTO GP0");
/* Compact encoder + engine requires 3,084 bytes in module scratch; the 1,024B
 * raw DMA ring borrows the arena's idle LCD callback stack tail only while
 * GP0 capture is armed and no LCD callback runs. */
typedef char sotto_gp0_scratch_budget_check[
    (sizeof(sl_engine_t)+sizeof(slim_enc_t)<=3084u)?1:-1];

#define GPIRQ_RING_SIZE 1024u
#define GPIRQ_VECTOR (0x20000000u+4u*(16u+9u))
#define GPIRQ_NVIC_MASK (1u<<9)
typedef struct {
    sl_pcm_t *pcm;
    const uint8_t *raw;
    uint32_t phase;
    int32_t area, dc;
    uint32_t old_vector, old_ahb, old_apb2;
    uint16_t old33, old34;
    uint8_t expect_tc, active, error, old_prio, armed, clocks, gpio, route, primed;
} gp0_tx_irq_t;

extern void gp0_irq_entry(void);
extern void gp0_irq_store_context(uint32_t);
extern uint32_t gp0_irq_load_context(void);
void gp0_irq_body(gp0_tx_irq_t *s);
__asm__(
  ".syntax unified\n"
  ".thumb\n"
  ".section .text.gp0_irq_entry,\"ax\",%progbits\n"
  ".align 2\n"
  ".global gp0_irq_entry\n"
  ".thumb_func\n"
  "gp0_irq_entry:\n"
  "push {r4, lr}\n"
  "adr r0, gp0_irq_context_word\n"
  "ldr r0, [r0]\n"
  "bl gp0_irq_body\n"
  "pop {r4, pc}\n"
  ".align 2\n"
  ".global gp0_irq_store_context\n"
  ".thumb_func\n"
  "gp0_irq_store_context:\n"
  "adr r1, gp0_irq_context_word\n"
  "str r0, [r1]\n"
  "bx lr\n"
  ".align 2\n"
  ".global gp0_irq_load_context\n"
  ".thumb_func\n"
  "gp0_irq_load_context:\n"
  "adr r0, gp0_irq_context_word\n"
  "ldr r0, [r0]\n"
  "bx lr\n"
  ".align 2\n"
  ".global gp0_irq_context_word\n"
  "gp0_irq_context_word:\n"
  ".word 0\n"
  ".previous\n"
);

void gp0_irq_body(gp0_tx_irq_t *s){
    volatile uint32_t *dma=(volatile uint32_t *)0x40020000u;
    volatile uint32_t *tim=(volatile uint32_t *)0x40014800u;
    if(!s||!s->active){dma[1]=15u;return;}
    uint32_t flags=dma[0]&15u, start=tim[9]&0xffffu;
    uint32_t exp=s->expect_tc?2u:4u;
    if((flags&8u)||(flags&6u)==6u||!(flags&exp)){s->error=2;goto fail;}
    dma[1]=15u;
    const uint32_t *p=(const uint32_t *)(s->raw+(s->expect_tc?512u:0u));
    s->expect_tc^=1u;
    #pragma clang loop unroll(disable)
    for(unsigned i=0;i<8u;i++){
        uint32_t acc=0;
        #pragma clang loop unroll(disable)
        for(unsigned j=0;j<16u;j++)acc+=*p++&0x02020202u;
        acc>>=1;
        acc=(acc&0x00ff00ffu)+((acc>>8)&0x00ff00ffu);
        uint32_t bits=(acc&0xffffu)+(acc>>16);
        int32_t x=2*(int32_t)bits-64;
        uint32_t np=s->phase+8000u;
        if(np<87260u){s->area+=x*8000;s->phase=np;}
        else{
            int32_t area=s->area+x*(int32_t)(87260u-s->phase);
            uint32_t mag=(uint32_t)(area<0?-area:area);
            int32_t q=(int32_t)((mag<<8)/87260u);
            int32_t c=area<0?-q:q;
            if(!s->primed){s->dc=c<<8;s->primed=1;}
            else s->dc+=((c<<8)-s->dc)>>7;
            int32_t smp=(c-(s->dc>>8))*8;
            if(smp>32767)smp=32767;
            if(smp<-32768)smp=-32768;
            s->phase=np-87260u;
            s->area=x*(int32_t)s->phase;
            if(sl_pcm_sample(s->pcm,(int16_t)smp)){s->error=3;goto fail;}
        }
    }
    if(((tim[9]-start)&0xffffu)>9000u){s->error=4;goto fail;}
    return;
fail:
    dma[2]=0;dma[1]=15u;s->active=0;
}

typedef struct{
    const k6_api_t *a;
    slim_enc_t *enc;
    sotto_io_t *io;
    gp0_tx_irq_t irq;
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
__attribute__((noinline)) static void stop(void*v){
    live_ctx_t*c=v;gp0_tx_irq_t*q=&c->irq;
    volatile uint32_t *dma=(volatile uint32_t *)0x40020000u;
    volatile uint32_t *tim=(volatile uint32_t *)0x40014800u;
    volatile uint32_t *rcc=(volatile uint32_t *)0x40021014u;
    if(q->armed){
        uint32_t pm;
        __asm volatile("mrs %0, primask\n cpsid i" : "=r"(pm) :: "memory");
        dma[2]=0;
        *(volatile uint32_t *)0xe000e180u=GPIRQ_NVIC_MASK;
        dma[1]=15u;
        *(volatile uint32_t *)0xe000e280u=GPIRQ_NVIC_MASK;
        dma[3]=0;dma[4]=0;dma[5]=0;
        *(volatile uint32_t *)GPIRQ_VECTOR=q->old_vector;
        *(volatile uint8_t *)0xe000e409u=q->old_prio;
        gp0_irq_store_context(0);
        q->active=0;q->armed=0;
        __asm volatile("msr primask, %0" :: "r"(pm) : "memory");
    }
    if(q->clocks){
        tim[0]=0;tim[3]=0;tim[4]=0;tim[9]=0;
        rcc[1]=q->old_apb2;rcc[0]=q->old_ahb;
        q->clocks=0;
    }
    if(q->gpio){
        c->a->fd_write(0x34,q->old34);
        c->a->fd_write(0x33,q->old33);
        q->gpio=0;
    }
    if(q->route){c->a->mic_stream(1,0,0);q->route=0;}
}
__attribute__((noinline)) static void end(void*v){
    live_ctx_t*c=v;stop(v);c->a->tx_off();
}
__attribute__((noinline,used)) static int sio_init_entry(sotto_io_t *c,const k6_api_t *a){
    return sio_init(c,a);
}
__attribute__((naked,noinline)) static int sio_init_on_stack(sotto_io_t *c,const k6_api_t *a,void *sp_top){
    __asm volatile(
        "push {r4, lr}\n"
        "mov r4, sp\n"
        "mov sp, r2\n"
        "bl sio_init_entry\n"
        "mov sp, r4\n"
        "pop {r4, pc}\n"
    );
}
int k6_main(const k6_api_t*a){
    unsigned room=0;
    uint8_t *scratch, *raw;
    sl_engine_t*s;slim_enc_t*e;sotto_io_t io;live_ctx_t c;sl_ops_t o;
    uint32_t t0,pressed,last_progress;
    uint8_t last_produced;
    int r;
    if(!a||a->level<30||a->abi!=1)return -3;
    scratch=a->scratch(&room);
    if(!scratch||((uintptr_t)scratch&3u)||room<sizeof(*s)+slim_enc_bytes()){
        a->say("SOTTO no RAM");return -8;
    }
    s=(sl_engine_t*)scratch;e=(slim_enc_t*)(scratch+sizeof(*s));
    raw=(uint8_t*)(((uintptr_t)scratch+room)&~(uintptr_t)3u);
    if(a->fd_read(0)!=0x4829||sio_init_on_stack(&io,a,(void*)((uintptr_t)raw&~(uintptr_t)7u))){
        a->say("SOTTO MIC codec");
        return -10;
    }
    memset(&c,0,sizeof(c));
    slim_enc_init(e);e->io=&io;
    c.a=a;c.enc=e;c.io=&io;
    o.encode=encode;o.flush=flush;o.start=start;o.poll=poll;
    o.stop_capture=stop;o.abort=end;o.end=end;
    a->lcd_text(0,"SOTTO GP0 BENCH");
    a->lcd_text(1,"GP0 IRQ9 / dummy load");
    a->lcd_text(2,"Hold PTT to speak");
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
    if(a->tx_on(25000u))return -5;
    if(a->mic_stream(7,0,0))goto fail;
    c.irq.route=1;
    if(a->mic_stream(8,(uint8_t*)&s->mic,87260u)!=0){
        volatile uint32_t *rcc=(volatile uint32_t *)0x40021014u;
        volatile uint32_t *dma=(volatile uint32_t *)0x40020000u;
        volatile uint32_t *tim=(volatile uint32_t *)0x40014800u;
        c.irq.old33=a->fd_read(0x33);c.irq.old34=a->fd_read(0x34);
        if(a->fd_write(0x33,(uint16_t)(c.irq.old33&~0x0100u)))goto fail;
        c.irq.gpio=1;
        if(a->fd_write(0x34,(uint16_t)((c.irq.old34&~0x000fu)|12u))||
           (a->fd_read(0x34)&0x000fu)!=12u)goto fail;
        a->delay_us(50000u);
        c.irq.old_ahb=rcc[0];c.irq.old_apb2=rcc[1];
        if(c.irq.old_apb2&(1u<<18))goto fail;
        rcc[0]=c.irq.old_ahb|1u;rcc[1]=c.irq.old_apb2|(1u<<18);
        c.irq.clocks=1;
        if((*(volatile uint32_t *)0x40010000u&3u)!=3u ||
           *(volatile uint32_t *)GPIRQ_VECTOR!=*(volatile uint32_t *)0x00000064u ||
           dma[2]||dma[3]||dma[4]||dma[5]||(dma[0]&15u)||
           (*(volatile uint32_t *)0xe000e100u&GPIRQ_NVIC_MASK)||
           (*(volatile uint32_t *)0xe000e200u&GPIRQ_NVIC_MASK)||
           gp0_irq_load_context())goto fail;
        tim[0]=0;tim[10]=0;tim[11]=0xffffu;tim[5]=1u;tim[4]=0;tim[3]=1u<<8;tim[0]=1u;
        c.irq.pcm=&s->mic;c.irq.raw=raw;
        c.irq.old_vector=*(volatile uint32_t *)GPIRQ_VECTOR;
        c.irq.old_prio=*(volatile uint8_t *)0xe000e409u;
        c.irq.active=1;c.irq.armed=1;
        uint32_t pm;
        __asm volatile("mrs %0, primask\n cpsid i" : "=r"(pm) :: "memory");
        gp0_irq_store_context((uint32_t)(uintptr_t)&c.irq);
        *(volatile uint32_t *)GPIRQ_VECTOR=(uint32_t)(uintptr_t)&gp0_irq_entry|1u;
        *(volatile uint8_t *)0xe000e409u=0x80u;
        *(volatile uint32_t *)0xe000e280u=GPIRQ_NVIC_MASK;
        dma[2]=0;dma[1]=15u;dma[4]=0x48000410u;
        dma[5]=(uint32_t)(uintptr_t)raw;dma[3]=GPIRQ_RING_SIZE;
        dma[2]=(3u<<12)|(1u<<7)|(1u<<5)|0x0eu|1u;
        *(volatile uint32_t *)0xe000e100u=GPIRQ_NVIC_MASK;
        __asm volatile("msr primask, %0" :: "r"(pm) : "memory");
    }
    t0=a->ms();last_progress=t0;last_produced=0;
    while(a->ms()-t0<20000u){
        if(c.irq.error)goto fail;
        r=a->mic_stream(3,0,0);
        if(r<0||a->key_down())goto fail;
        if(!r&&s->phase==SL_CAPTURE){
            if(sl_engine_release(s,&o,&c))goto fail;
        }
        if(s->phase==SL_CAPTURE){
            if(s->mic.produced!=last_produced){
                last_produced=s->mic.produced;last_progress=a->ms();
            }else if(a->ms()-last_progress>100u)goto fail;
        }
        r=sl_engine_tick(s,&o,&c);
        if(r<0)goto fail;
        if(r==1)return (int)s->tx.encoded;
        if(s->mic.produced==s->mic.consumed&&!s->pending)a->delay_us(300);
    }
fail:
    end(&c);a->say("SOTTO TX aborted");return -12;
}
