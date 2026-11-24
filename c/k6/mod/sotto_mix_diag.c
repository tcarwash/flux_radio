/* Experimental physical Sotto encoder + concurrent native FSK test.
 * One guarded Sotto-1200 voice packet with real mic PCM, no store-forward.
 * At most 1.25 s of sampling. Requires dummy load and physical PTT.
 * Never transmits on module entry. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 29
#define K6_MODULE_OPT z
#include "../k6_mod.h"
#include "sotto_m0rt.h"
#include "sotto_tx_codec_io.h"
#include "sotto_slim_context.inc"
#include "../../fixed/fx_tables.c"
#include "sotto_live_engine.h"
K6_MODULE_NAME("DV MIX2");
typedef struct {
    sl_pcm_t pcm;
    uint16_t words[33];
    uint8_t bytes[48];
} mix_t;
/* mix_t is 758 bytes on the Cortex-M0. The Sotto encoder contains
 * int32_t fields and MUST NOT start at scratch+758 (2 mod 4).
 * Align the offset, not merely the input scratch address. */
#define MIX_ENCODER_OFF ((sizeof(mix_t) + _Alignof(slim_enc_t)-1u) & ~(_Alignof(slim_enc_t)-1u))
_Static_assert(_Alignof(slim_enc_t)==4u, "Requalify Sotto encoder alignment");
_Static_assert(MIX_ENCODER_OFF % _Alignof(slim_enc_t)==0u, "Encoder must be aligned");
static void hex4(char *p,unsigned v){
    static const char d[]="0123456789ABCDEF";
    for(unsigned i=0;i<4;i++)p[i]=d[(v>>(12-4*i))&15u];
    p[4]=0;
}
#ifndef SOTTO_DIAG_HOLD_MS
#define SOTTO_DIAG_HOLD_MS 7000u
#endif
static int display(const k6_api_t *a,const char *state,unsigned blocks,unsigned max_ms,int code){
    char line[7];unsigned t;
    a->tx_off();
    a->lcd_text(0,"SOTTO DV MIX2");a->lcd_text(1,state);
    line[0]='B';line[1]='=';hex4(line+2,blocks);a->lcd_text(2,line);
    line[0]='T';line[1]='=';hex4(line+2,max_ms);a->lcd_text(3,line);
    a->lcd_flush();t=a->ms();
    while(a->ms()-t<SOTTO_DIAG_HOLD_MS)a->delay_us(20000u);
    return code;
}
int k6_main(const k6_api_t *a){
    unsigned room=0,blocks=0,frames=0,peak=0;
    uint8_t *scratch=a->scratch(&room);
    mix_t *s=(mix_t*)scratch;
    slim_enc_t *e=(slim_enc_t*)(scratch+MIX_ENCODER_OFF);
    sotto_io_t io;
    uint8_t six[6];
    uint32_t t,started=0,last_progress=0;
    unsigned ack=0;
    const char *why="WAIT PTT";
    int code=-2,r;
    if(!a||a->level<29||!scratch||((uintptr_t)scratch&3u)||room<MIX_ENCODER_OFF+slim_enc_bytes())return -3;
    /* Make an alignment regression return safely even in emulators that
     * incorrectly permit Cortex-M0 misaligned 32-bit loads/stores. */
    if(((uintptr_t)e & (_Alignof(slim_enc_t)-1u))!=0u)return -3;
    if(a->fd_read(0)!=0x4829||sio_init(&io,a))return display(a,"TABLES FAILED",0,0,-4);
    slim_enc_init(e);e->io=&io;
    s->pcm.produced=s->pcm.consumed=s->pcm.offset=s->pcm.lost=0;
    a->lcd_text(0,"SOTTO DV MIX2");a->lcd_text(1,"HOLD PTT 2 SEC");a->lcd_flush();
    t=a->ms();
    while(a->ms()-t<15000u){
        r=a->mic_stream(3,0,0);
        if(r<0){why="PTT READ ERROR";code=-5;goto done;}
        if(a->key_down()){why="KEY ABORT";code=-6;goto done;}
        if(r==1){a->delay_us(30000u);if(a->mic_stream(3,0,0)==1)break;}
        a->delay_us(3000u);
    }
    if(a->ms()-t>=15000u){code=-7;goto done;}
    if(a->tx_on(2500u)){why="TX REFUSED";code=-8;goto done;}
    if(a->mic_stream(0,(uint8_t*)&s->pcm,sizeof(s->pcm))){why="MIC INIT FAIL";code=-9;goto stop;}
    t=a->ms();last_progress=t;
    while(a->ms()-t<1250u){
        r=a->mic_stream(3,0,0);
        if(r!=1){why="PTT DROPPED";code=-10;goto stop;}
        if(a->key_down()){why="KEY ABORT";code=-11;goto stop;}
        if(s->pcm.lost){why="PCM OVERRUN";code=-12;goto stop;}
        if(started&&!ack){
            r=a->fsk_async(1,0,0);
            if(r<0){why="FSK POLL FAIL";code=-14;goto stop;}
            if(r==1){ack=1;}
        }
        if(s->pcm.produced!=s->pcm.consumed){
            uint8_t tail=s->pcm.consumed;
            unsigned time=a->ms();
            r=slim_encode10(e,s->pcm.pcm[tail&3u],six);
            s->pcm.consumed=(uint8_t)(tail+1u);
            unsigned elapsed=a->ms()-time;
            if(elapsed>peak)peak=elapsed;
            if(r<0||io.fault){why="ENCODER FAILED";code=-15;goto stop;}
            blocks++;last_progress=a->ms();
            if(r==1&&frames<8u){
                for(unsigned i=0;i<6u;i++)s->bytes[frames*6u+i]=six[i];
                frames++;
            }
            if(frames==8u&&!started){
                if(dv_guard33_build_words(s->words,s->bytes,8u,112u)!=33u){why="PACKET FAILED";code=-16;goto stop;}
                if(a->fsk_async(0,s->words,33u)){why="FSK START FAIL";code=-17;goto stop;}
                started=1;
            }
        }else a->delay_us(250u);
        if(a->ms()-last_progress>100u){why="PCM STALLED";code=-18;goto stop;}
        if(started&&ack&&blocks>=100u){why="VOICE ACK";code=77;goto stop;}
    }
    why=!started?"NO VOICE FRAME":!ack?"FSK NO ACK":"VOICE ACK";
    code=started&&ack?77:-19;
stop:
    a->mic_stream(1,0,0);
done:
    return display(a,why,blocks,peak,code);
}
