/* API29 bounded simultaneous PCM + one guarded FDV1 control packet.
 * No Sotto encoding. Only TX on an explicit physical PTT press.
 * Dummy load required. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 29
#define K6_MODULE_OPT z
#include "../k6_mod.h"
#include "dv_guard33_session.h"
K6_MODULE_NAME("FSK DIAG");
typedef struct {
    int16_t pcm[4][80];
    volatile uint8_t produced,consumed,offset,lost;
    uint16_t words[33];
} fsk_diag_t;
static void hex4(char *p,unsigned v){
    static const char hex[]="0123456789ABCDEF";
    for(unsigned i=0;i<4;i++)p[i]=hex[(v>>(12u-4u*i))&15u];
    p[4]=0;
}
static int show(const k6_api_t *a,const char *text,unsigned count,int status){
    char line[7];
    a->lcd_text(0,"SOTTO FSK DIAG");
    a->lcd_text(1,text);
    line[0]='B';line[1]='=';hex4(line+2,count);a->lcd_text(2,line);
    line[0]='R';line[1]='=';hex4(line+2,(unsigned)status);a->lcd_text(3,line);
    a->lcd_flush();
    unsigned start=a->ms();
    while(a->ms()-start<7000u)a->delay_us(20000u);
    return status;
}
int k6_main(const k6_api_t*a){
    unsigned room=0,blocks=0;
    uint8_t *scratch=a->scratch(&room);
    fsk_diag_t *s=(fsk_diag_t*)scratch;
    uint32_t t,begin;
    int r=0,code=-1;
    const char *status="PTT NOT HELD";
    if(!a||a->level<29||!scratch||((uintptr_t)scratch&3u)||room<sizeof(*s))return -3;
    s->produced=s->consumed=s->offset=s->lost=0;
    if(dv_session_build_words(s->words,DV_SESSION_BEGIN,0x534f5454u,0x46534b31u,112,0,0,0)!=33)return -4;
    a->lcd_text(0,"SOTTO FSK DIAG");a->lcd_text(1,"HOLD PTT 1 SEC");a->lcd_flush();
    t=a->ms();
    while(a->ms()-t<15000u){
        r=a->mic_stream(3,0,0);
        if(r<0){status="PTT READ FAIL";code=-5;goto done;}
        if(a->key_down()){status="KEY ABORT";code=-6;goto done;}
        if(r==1){a->delay_us(30000u);if(a->mic_stream(3,0,0)==1)break;}
        a->delay_us(3000u);
    }
    if(a->ms()-t>=15000u){code=-7;goto done;}
    if(a->tx_on(1800u)){status="TX REFUSED";code=-8;goto done;}
    if(a->mic_stream(0,(uint8_t*)s,644u)){status="MIC INIT FAIL";code=-9;goto stop;}
    t=a->ms();
    /* Allow five 10-ms audio blocks before invoking FSK while capture runs. */
    while(a->ms()-t<120u){
        r=a->mic_stream(3,0,0);
        if(r!=1){status="PTT DROPPED";code=-10;goto stop;}
        if(a->key_down()){status="KEY ABORT";code=-11;goto stop;}
        if(s->lost){status="PCM OVERRUN";code=-12;goto stop;}
        if(s->produced!=s->consumed){blocks+=(uint8_t)(s->produced-s->consumed);s->consumed=s->produced;}
        if(blocks>=5u)break;
        a->delay_us(1000u);
    }
    if(blocks<5u){status="NO PCM";code=-13;goto stop;}
    r=a->fsk_async(0,s->words,33u);
    if(r){status="FSK START FAIL";code=r;goto stop;}
    begin=a->ms();
    while(a->ms()-begin<700u){
        if(s->lost){status="PCM OVERRUN";code=-12;goto stop;}
        if(s->produced!=s->consumed){blocks+=(uint8_t)(s->produced-s->consumed);s->consumed=s->produced;}
        r=a->fsk_async(1,0,0);
        if(r<0){status="FSK POLL FAIL";code=r;goto stop;}
        if(r==1){status="FSK ACK";code=77;goto stop;}
        a->delay_us(2500u);
    }
    status="FSK TIMEOUT";code=-14;
stop:
    a->mic_stream(1,0,0);
    a->tx_off();
done:
    return show(a,status,blocks,code);
}
