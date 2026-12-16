#include "gp0_rx_pcm.h"
#ifdef GRP_TARGET_TEST
#define assert(x) do { if(!(x)) __builtin_trap(); } while(0)
#else
#include <assert.h>
#endif
/* 5 density samples/cycle, ~17.8 kHz nominal IF. */
static void fill(grx_half *h,uint32_t first){
    static const int8_t wave[]={0,48,30,-30,-48};
    h->first_density=first;
    static unsigned phase;
    for(unsigned i=0;i<8;i++){h->density[i]=wave[phase];if(++phase==5)phase=0;}
}
int main(void){
    grp_pcm s={0};grx_half h;int16_t out[80];uint32_t first;
    assert(grp_init(&s,0,80)==FSS_INVALID);
    assert(grp_init(&s,89000,80)==0);
    uint32_t n=0,blocks=0;
    for(;n<89000;n+=8){
        fill(&h,n);assert(grp_push(&s,&h)==0);
        int r=grp_take(&s,&first,out,80);
        if(r==0){assert(first==blocks*80);blocks++;}
        else assert(r==FSS_EMPTY);
    }
    assert(s.sample_next==8000&&blocks==100&&s.lost_samples==0&&s.crossings>16000);
    /* Three blocks with no consumer, two retained and one dropped. */
    while(s.sample_next<8240){fill(&h,n);assert(grp_push(&s,&h)==0);n+=8;}
    assert(s.count==2&&s.lost_samples==80);
    assert(grp_take(&s,&first,out,80)==0&&first==8000);
    assert(grp_take(&s,&first,out,80)==0&&first==8080);
    while(s.sample_next<8320){fill(&h,n);assert(grp_push(&s,&h)==0);n+=8;}
    assert(grp_take(&s,&first,out,80)==0&&first==8240);
    fill(&h,n+8);assert(grp_push(&s,&h)==GRX_ORDER);
    assert(grp_take(&s,&first,out,80)==GRX_ORDER);
    assert(grp_init(&s,89000,80)==0);
    fill(&h,0);h.density[7]=65;assert(grp_push(&s,&h)==GRX_FAULT);
    assert(s.density_next==0);
    return 0;
}
