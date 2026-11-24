/* API29 non-packet, low-power microphone/IRQ bench diagnostic.
 * Uses the host PA-off TX lease only; does not invoke FSK or enable PA.
 * Observe on dummy load; do not send actual messages.
 */
#define K6_MODULE_LEVEL 29
#define K6_MODULE_OPT z
#include "../k6_mod.h"
K6_MODULE_NAME("MIC DIAG");
typedef struct {
    int16_t pcm[4][80];
    volatile uint8_t produced,consumed,offset,lost;
} mic_ring_t;
static void number(char *p,unsigned v){
    static const char h[]="0123456789ABCDEF";
    for(unsigned i=0;i<4;i++)p[i]=h[(v>>(12-4*i))&15];
    p[4]=0;
}
static void show(const k6_api_t*a,const char*status,unsigned frames,unsigned peak){
    char n[8];
    a->lcd_text(0,"MIC / TIM17 DIAG");
    a->lcd_text(1,status);
    n[0]='B';n[1]='=';number(n+2,frames);
    a->lcd_text(2,n);
    n[0]='C';n[1]='=';number(n+2,peak);
    a->lcd_text(3,n);
    a->lcd_flush();
}
int k6_main(const k6_api_t*a){
    unsigned room=0,blocks=0,peak=0;
    uint8_t *p=a->scratch(&room);
    mic_ring_t *m=(mic_ring_t*)p;
    uint32_t start,ms;
    const char*msg="NO PTT";
    int r=0,retval=-11;
    if(a->level<29||!p||room<sizeof(*m))return -3;
    m->produced=0;m->consumed=0;m->offset=0;m->lost=0;
    show(a,"PRESS PTT",0,0);
    start=a->ms();
    while(a->ms()-start<20000u){
        if(a->key_down()){msg="KEY BEFORE PTT";goto report;}
        r=a->mic_stream(3,0,0);
        if(r<0){msg="PTT READ FAIL";goto report;}
        if(r==1){
            a->delay_us(30000);
            if(a->mic_stream(3,0,0)==1)break;
        }
        a->delay_us(3000);
    }
    if(a->ms()-start>=20000u)goto report;
    if(a->key_down()){msg="KEY WITH PTT";goto report;}
    if(a->tx_on(1000)){msg="TX REFUSED";goto report;}
    r=a->mic_stream(0,(uint8_t*)m,sizeof(*m));
    if(r){msg="MIC INIT FAIL";goto dekey;}
    start=a->ms();
    while(a->ms()-start<200u){
        r=a->mic_stream(3,0,0);
        if(r!=1){msg=r<0?"PTT API FAIL":"PTT DROPPED";goto stop;}
        if(a->key_down()){msg="KEY WITH TX";goto stop;}
        if(m->lost){msg="PCM OVERRUN";goto stop;}
        if(m->produced!=m->consumed){
            blocks+=(uint8_t)(m->produced-m->consumed);
            m->consumed=m->produced;
        }
        a->delay_us(2000);
    }
    msg=blocks>=15?"CAPTURE OK":"NO PCM SAMPLES";
    retval=blocks>=15?77:-11;
stop:
    peak=a->mic_stream(2,0,0);
    a->mic_stream(1,0,0);
dekey:
    a->tx_off();
report:
    show(a,msg,blocks,peak);
    ms=a->ms();
    while(a->ms()-ms<7000u)a->delay_us(20000);
    return retval;
}
