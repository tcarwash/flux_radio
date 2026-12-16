/* SPDX-License-Identifier: MIT */
#include "gp0_rx_stage.h"
static int fail(grx_stage *s,int code) {
    s->fault=code;s->fault_count++;return code;
}
/* While HT is pending, DMA must be writing the second half;
 * while TC is pending, DMA must be writing the first half.
 * NDTR zero is ambiguous at reload and is rejected. */
static int safe(uint32_t n,uint32_t flag) {
    return flag==GRX_HT?(n>0 && n<=GRX_HALF):(n>GRX_HALF && n<=GRX_RING);
}
int grx_reduce(grx_stage *s,const grx_dma_ops *ops,void *ctx,
               const volatile uint32_t raw[GRX_RING/4],grx_half *out) {
    if(!s||!ops||!ops->flags||!ops->remaining||!ops->ack||!raw||!out)
        return GRX_FAULT;
    if(s->fault)return s->fault;
    uint32_t f=ops->flags(ctx)&(GRX_HT|GRX_TC|GRX_TE);
    if(f&GRX_TE)return fail(s,GRX_TRANSFER);
    if(!f)return GRX_EMPTY;
    uint32_t expected=s->expect_tc?GRX_TC:GRX_HT;
    if(f!=expected)return fail(s,GRX_ORDER);
    if(!safe(ops->remaining(ctx),f))return fail(s,GRX_OVERWRITE);
    if(s->half_index>=UINT32_MAX/GRX_DENSITIES)return fail(s,GRX_LIMIT);
    /* Acknowledge only the observed flag. If either boundary is reached
     * during reduction, leave the new flag pending and invalidate this half. */
    ops->ack(ctx,f);
    int8_t tmp[GRX_DENSITIES];
    unsigned offset=s->expect_tc?GRX_HALF/4:0;
    for(unsigned g=0;g<GRX_DENSITIES;g++){
        unsigned n=0;
        for(unsigned i=0;i<GRX_GROUP/4;i++) n+=raw[offset+g*(GRX_GROUP/4)+i]&0x02020202u;
        n>>=1;
        n=(n&0x00ff00ffu)+((n>>8)&0x00ff00ffu);
        n=(n&0xffffu)+(n>>16);
        tmp[g]=(int8_t)((int)(2*n)-GRX_GROUP);
    }
    uint32_t n=ops->remaining(ctx);
    uint32_t after=ops->flags(ctx)&(GRX_HT|GRX_TC|GRX_TE);
    if(after&GRX_TE)return fail(s,GRX_TRANSFER);
    if(after||!safe(n,f))return fail(s,GRX_OVERWRITE);
    out->first_density=s->half_index*GRX_DENSITIES;
    for(unsigned g=0;g<GRX_DENSITIES;g++)out->density[g]=tmp[g];
    s->half_index++;s->expect_tc^=1;
    return GRX_OK;
}
