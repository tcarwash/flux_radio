/* Offline fixture: modeled signed densities -> packed raw GPIO -> DMA reduction
 * -> FM discriminator -> foreground capture pump -> indexed PCM blocks. */
#include "gp0_rx_pcm.h"
#include "sample_capture.h"
#include <stdio.h>
#include <stdlib.h>
typedef struct {
    grx_stage stage;grp_pcm pcm;uint32_t raw[256];
    uint32_t flags,remaining;
} model;
static uint32_t flags(void *p){return ((model*)p)->flags;}
static uint32_t remaining(void *p){return ((model*)p)->remaining;}
static void ack(void *p,uint32_t f){((model*)p)->flags&=~f;}
static const grx_dma_ops dma={flags,remaining,ack};
static int open_model(void *p,const fss_config *cfg){
    model *m=p;
    return cfg->format==FSS_PCM16&&cfg->rate_hz==8000&&cfg->source==GRP_SOURCE
        ?grp_init(&m->pcm,m->pcm.fs,(uint8_t)cfg->frames):FSS_UNAVAILABLE;
}
static int poll_model(void *p,uint32_t *first,int16_t *out,uint16_t n){
    return grp_take(&((model*)p)->pcm,first,out,n);
}
static int close_model(void *p){(void)p;return 0;}
static const fsc_ops ops={open_model,poll_model,close_model};
int main(int argc,char **argv){
    if(argc!=2)return 2;
    model m={0};m.pcm.fs=(uint32_t)strtoul(argv[1],0,10);
    fsc_capture c={0};fss_config cfg={8000,64,FSS_PCM16,GRP_SOURCE};
    int16_t queue[256],scratch[64],out[64];uint32_t token;fss_block meta;
    if(fsc_open(&c,&ops,&m,1,&cfg,queue,256,4,&token))return 3;
    int8_t in[8];unsigned half=0;
    while(fread(in,1,8,stdin)==8){
        volatile uint8_t *raw=(volatile uint8_t*)m.raw+half*512;
        for(unsigned g=0;g<8;g++){
            if(in[g]<-64||in[g]>64||(in[g]&1))return 4;
            unsigned ones=(unsigned)(in[g]+64)/2;
            for(unsigned i=0;i<64;i++)raw[g*64+i]=(uint8_t)(i<ones?2:0);
        }
        m.flags=half?GRX_TC:GRX_HT;m.remaining=half?1024:512;
        grx_half h;
        if(grx_reduce(&m.stage,&dma,&m,m.raw,&h)||grp_push(&m.pcm,&h))return 5;
        int rc=fsc_pump(&c,token,scratch,64);
        if(rc==FSS_OK){
            if(fss_read(&c.queue,token,&meta,out,64)||meta.flags)return 6;
            if(fwrite(out,sizeof(int16_t),64,stdout)!=64)return 7;
        }else if(rc!=FSS_EMPTY)return 8;
        half^=1;
    }
    if(ferror(stdin)||m.pcm.lost_samples||m.pcm.bad_periods)return 9;
    return fsc_close(&c,token)!=0;
}
