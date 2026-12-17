#include "gp0_rx_stage.h"
#ifdef GRX_TARGET_TEST
#define assert(x) do { if (!(x)) __builtin_trap(); } while(0)
#else
#include <assert.h>
#endif
typedef struct {uint32_t flags,remaining,ack,inject,reads;} fake;
static uint32_t flags(void *p){
    fake *f=p;if(++f->reads==2)f->flags|=f->inject;return f->flags;
}
static uint32_t remain(void *p){return ((fake*)p)->remaining;}
static void ack(void *p,uint32_t bit){fake *f=p;f->ack=bit;f->flags&=~bit;}
static const grx_dma_ops ops={flags,remain,ack};
int main(void){
    uint32_t raw[256];uint8_t *bytes=(uint8_t*)raw;grx_stage s={0};grx_half out={0};fake f={0};
    for(unsigned i=0;i<1024;i++)bytes[i]=(i<512?((i/64)&1u):1u)*2u;
    assert(grx_reduce(&s,&ops,&f,raw,&out)==GRX_EMPTY);
    f=(fake){GRX_HT,500,0,0,0};
    assert(grx_reduce(&s,&ops,&f,raw,&out)==GRX_OK&&out.first_density==0&&f.ack==GRX_HT);
    for(unsigned i=0;i<8;i++)assert(out.density[i]==(i&1u?64:-64));
    f=(fake){GRX_TC,1000,0,0,0};
    assert(grx_reduce(&s,&ops,&f,raw,&out)==GRX_OK&&out.first_density==8);
    for(unsigned i=0;i<8;i++)assert(out.density[i]==64);
    f=(fake){GRX_HT|GRX_TC,500,0,0,0};
    assert(grx_reduce(&s,&ops,&f,raw,&out)==GRX_ORDER&&!f.ack);
    assert(grx_reduce(&s,&ops,&f,raw,&out)==GRX_ORDER&&s.fault_count==1);
    s=(grx_stage){0};f=(fake){GRX_HT,600,0,0,0};
    assert(grx_reduce(&s,&ops,&f,raw,&out)==GRX_OVERWRITE&&!f.ack);
    s=(grx_stage){0};f=(fake){GRX_HT,500,0,GRX_TC,0};
    out.first_density=99;
    assert(grx_reduce(&s,&ops,&f,raw,&out)==GRX_OVERWRITE&&out.first_density==99);
    assert(f.flags==GRX_TC&&f.ack==GRX_HT);
    s=(grx_stage){0};f=(fake){GRX_TE,0,0,0,0};
    assert(grx_reduce(&s,&ops,&f,raw,&out)==GRX_TRANSFER&&!f.ack);
    s=(grx_stage){0};f=(fake){GRX_HT,0,0,0,0};
    assert(grx_reduce(&s,&ops,&f,raw,&out)==GRX_OVERWRITE);
    s=(grx_stage){0};s.half_index=UINT32_MAX/8u;f=(fake){GRX_HT,500,0,0,0};
    assert(grx_reduce(&s,&ops,&f,raw,&out)==GRX_LIMIT);
    return 0;
}
