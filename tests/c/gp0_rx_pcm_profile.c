/* Isolated instruction-count fixture. No physical timing or actual DMA. */
#include "gp0_rx_pcm.h"
static grx_stage stage;
static grp_pcm pcm;
static uint32_t raw[256];
static uint32_t status,ndtr,phase;
static uint32_t flags(void *p){(void)p;return status;}
static uint32_t remaining(void *p){(void)p;return ndtr;}
static void ack(void *p,uint32_t f){(void)p;status&=~f;}
static const grx_dma_ops ops={flags,remaining,ack};
int setup(void){return grp_init(&pcm,89000,80);}
int prepare(void){
    static const int8_t wave[]={0,48,30,-30,-48};
    unsigned half=stage.expect_tc?1:0;
    uint8_t *b=(uint8_t*)raw+half*512;
    for(unsigned g=0;g<8;g++){
        unsigned n=(unsigned)(wave[phase]+64)/2;
        if(++phase==5)phase=0;
        for(unsigned i=0;i<64;i++)b[g*64+i]=(uint8_t)(i<n?2:0);
    }
    status=half?GRX_TC:GRX_HT;ndtr=half?1024:512;return 0;
}
int irq_step(void){
    grx_half h;int r=grx_reduce(&stage,&ops,0,raw,&h);
    return r?r:grp_push(&pcm,&h);
}
int drain(void){
    int16_t out[80];uint32_t first;
    int r=grp_take(&pcm,&first,out,80);return r<0?r:0;
}
