/* SPDX-License-Identifier: MIT */
#include "sample_rx_resources.h"
static int valid(const srx_lease *s,const srx_ops *ops) {
    return s&&ops&&ops->claim&&ops->release;
}
int srx_close(srx_lease *s,const srx_ops *ops,void *ctx) {
    if(!valid(s,ops))return SRX_INVALID;
    for(unsigned i=SRX_COUNT;i>0;i--){
        unsigned r=i-1,bit=1u<<r;
        if(!(s->held&bit))continue;
        if(ops->release(ctx,r)!=SRX_OK){s->fault=1;return SRX_QUARANTINED;}
        s->held&=(uint8_t)~bit;
    }
    s->fault=0;
    return SRX_OK;
}
int srx_open(srx_lease *s,const srx_ops *ops,void *ctx) {
    if(!valid(s,ops))return SRX_INVALID;
    if(s->held||s->fault)return SRX_BUSY;
    for(unsigned r=0;r<SRX_COUNT;r++){
        int rc=ops->claim(ctx,r);
        if(rc!=SRX_OK){
            if(rc==SRX_QUARANTINED)s->held|=(uint8_t)(1u<<r);
            if(srx_close(s,ops,ctx)!=SRX_OK)return SRX_QUARANTINED;
            return rc==SRX_BUSY?SRX_BUSY:SRX_IO;
        }
        s->held|=(uint8_t)(1u<<r);
    }
    return SRX_OK;
}
