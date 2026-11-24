/* Sotto encoder + TIM17 microphone stress diagnostic, NO FSK packet TX.
 * The host provides an already guarded PA-off TX lease. Dummy load only.
 */
#define K6_MODULE_LEVEL 29
#define K6_MODULE_OPT z
#include "../k6_mod.h"
#include "sotto_m0rt.h"
#include "sotto_tx_codec_io.h"
#include "sotto_slim_context.inc"
#include "../../fixed/fx_tables.c"
#include "sotto_live_engine.h"
K6_MODULE_NAME("ENC DIAG");
static void hx(char *p,unsigned v){
    static const char hex[]="0123456789ABCDEF";
    for(unsigned i=0;i<4;i++)p[i]=hex[(v>>(12-4*i))&15];
    p[4]=0;
}
static int screen(const k6_api_t*a,const char*why,unsigned blocks,unsigned peak,unsigned latency){
    char b[7];
    a->tx_off();
    a->lcd_text(0,"ENC / TIM17 DIAG");
    a->lcd_text(1,why);
    b[0]='B';b[1]='=';hx(b+2,blocks);a->lcd_text(2,b);
    b[0]='T';b[1]='=';hx(b+2,latency);a->lcd_text(3,b);
    a->lcd_flush();
    unsigned t=a->ms();
    while(a->ms()-t<7000u)a->delay_us(20000);
    return (int)(peak&0x7fff);
}
int k6_main(const k6_api_t*a){
    unsigned room=0,done=0,frames=0,max_ms=0,peak=0,accepted=0;
    uint8_t *sp=a->scratch(&room);
    sl_pcm_t *ring=(sl_pcm_t*)sp;
    slim_enc_t *enc=(slim_enc_t*)(sp+sizeof(*ring));
    sotto_io_t io;
    uint8_t six[6];
    const char *why="WAIT PTT";
    unsigned now,started;
    int r;
    if(a->level<29||!sp||((uintptr_t)sp&3)||room<sizeof(*ring)+slim_enc_bytes())return -3;
    if(a->fd_read(0)!=0x4829||sio_init(&io,a))return screen(a,"BAD SPI TABLES",0,0,0);
    slim_enc_init(enc);enc->io=&io;
    ring->produced=ring->consumed=ring->offset=ring->lost=0;
    a->lcd_text(0,"SOTTO ENC DIAG");
    a->lcd_text(1,"HOLD PTT 1 SEC");
    a->lcd_flush();
    started=a->ms();
    while(a->ms()-started<20000u){
        r=a->mic_stream(3,0,0);
        if(r<0){why="PTT API ERROR";goto report;}
        if(a->key_down()){why="KEY ABORT";goto report;}
        if(r==1){
            a->delay_us(30000);
            if(a->mic_stream(3,0,0)==1)break;
        }
        a->delay_us(3000);
    }
    if(a->ms()-started>=20000u)goto report;
    if(a->tx_on(3000)){why="TX REFUSED";goto report;}
    if(a->mic_stream(0,(uint8_t*)ring,sizeof(*ring))){why="MIC INIT ERROR";goto stop;}
    started=a->ms();
    why="NO AUDIO";
    while(a->ms()-started<1100u){
        r=a->mic_stream(3,0,0);
        if(r!=1){why=r<0?"PTT API ERROR":"PTT RELEASED";break;}
        if(a->key_down()){why="KEY ABORT";break;}
        if(ring->lost){why="PCM OVERRUN";break;}
        if(ring->produced!=ring->consumed){
            uint8_t tail=ring->consumed;
            now=a->ms();
            r=slim_encode10(enc,ring->pcm[tail&3u],six);
            ring->consumed=(uint8_t)(tail+1u);
            unsigned elapsed=a->ms()-now;
            if(elapsed>max_ms)max_ms=elapsed;
            if(r<0||io.fault){why="SPI / CODEC FAIL";break;}
            done++;if(r==1)frames++;
            why="ENCODE OK";
        }else a->delay_us(250);
    }
    if(ring->lost)why="PCM OVERRUN";
    if(done<15&&!ring->lost&&why[0]=='E')why="TOO FEW BLOCKS";
    peak=a->mic_stream(2,0,0);
stop:
    a->mic_stream(1,0,0);
report:
    // First 4 digits: number of 10ms blocks processed.
    // Second value: peak encoder elapsed time per block in milliseconds.
    (void)frames;
    return screen(a,why,done,peak,max_ms);
}
