/* SPDX-License-Identifier: MIT */
#include "sample_capture.h"
static int valid(const fsc_capture *c,uint32_t lease) {
    return c && c->state!=FSC_IDLE && c->queue.owner &&
           lease && lease==c->queue.generation;
}
int fsc_open(fsc_capture *c,const fsc_ops *ops,void *ctx,uint32_t owner,
             const fss_config *cfg,int16_t *storage,size_t words,
             uint8_t slots,uint32_t *lease) {
    if(!c||!lease) return FSS_INVALID;
    if(c->state!=FSC_IDLE) return FSS_BUSY;
    if(!ops||!ops->open||!ops->poll||!ops->close) return FSS_UNAVAILABLE;
    uint32_t token;
    int r=fss_start(&c->queue,owner,cfg,storage,words,slots,&token);
    if(r) return r;
    r=ops->open(ctx,cfg);
    if(r==FSC_QUARANTINED) {
        c->ops=ops;c->ctx=ctx;c->state=FSC_FAULT;c->last_error=r;
        *lease=token;
        return r;
    }
    if(r!=FSS_OK) {
        fss_stop(&c->queue,token);
        c->last_error=r<0?r:FSC_IO;
        return c->last_error;
    }
    c->ops=ops;c->ctx=ctx;c->state=FSC_RUNNING;c->last_error=0;
    *lease=token;
    return FSS_OK;
}
int fsc_close(fsc_capture *c,uint32_t lease) {
    if(!valid(c,lease)) return FSS_STALE;
    int r=c->ops->close(c->ctx);
    if(r!=FSS_OK) {
        c->state=FSC_FAULT;c->last_error=r<0?r:FSC_IO;
        return c->last_error; /* Keep memory and lease until quiescent. */
    }
    r=fss_stop(&c->queue,lease);
    c->ops=0;c->ctx=0;c->state=FSC_IDLE;
    return r;
}
int fsc_pump(fsc_capture *c,uint32_t lease,int16_t *scratch,size_t words) {
    if(!valid(c,lease)) return FSS_STALE;
    if(c->state!=FSC_RUNNING) return FSC_IO;
    const fss_config *cfg=&c->queue.config;
    if(!scratch||words<(size_t)cfg->frames*(cfg->format==FSS_IQ16?2u:1u))
        return FSS_INVALID;
    uint32_t first=0;
    int r=c->ops->poll(c->ctx,&first,scratch,cfg->frames);
    if(r==FSS_EMPTY) return r;
    if(r==FSS_OK) {
        r=fss_push(&c->queue,lease,first,scratch,cfg->frames);
        if(r==FSS_OK||r==FSS_DROPPED) return r;
    }
    int error=r<0?r:FSC_IO;
    c->state=FSC_FAULT;
    (void)fsc_close(c,lease);
    c->last_error=error;
    return error;
}
int fsc_revoke(fsc_capture *c,uint32_t owner) {
    if(!c||!owner) return FSS_INVALID;
    if(c->state==FSC_IDLE) return FSS_OK;
    if(c->queue.owner!=owner) return FSC_DENIED;
    return fsc_close(c,c->queue.generation);
}
