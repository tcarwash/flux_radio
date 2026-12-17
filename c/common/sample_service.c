/* SPDX-License-Identifier: MIT */
#include "sample_service.h"
static unsigned stride(const fss_config *c) { return c->format==FSS_IQ16?2u:1u; }
static int owns(const fss_service *s,uint32_t lease) {
    return s && s->owner && lease && s->generation==lease;
}
static void copy_words(int16_t *dst,const int16_t *src,unsigned n) {
    for(unsigned i=0;i<n;i++) dst[i]=src[i];
}
int fss_start(fss_service *s,uint32_t owner,const fss_config *cfg,
              int16_t *storage,size_t words,uint8_t slots,uint32_t *lease) {
    if(!s||!owner||!cfg||!storage||!lease||!slots||slots>FSS_MAX_BLOCKS||
       !cfg->source||!cfg->rate_hz||!cfg->frames||cfg->frames>FSS_MAX_FRAMES||
       (cfg->format!=FSS_PCM16&&cfg->format!=FSS_IQ16)||
       words<(size_t)slots*cfg->frames*stride(cfg)) return FSS_INVALID;
    if(s->owner) return FSS_BUSY;
    if(s->generation==UINT32_MAX) return FSS_EXHAUSTED;
    s->generation++;
    s->owner=owner; s->config=*cfg; s->storage=storage; s->slots=slots;
    s->read=s->count=0; s->next_frame=s->delivered_frames=s->lost_frames=0;
    *lease=s->generation;
    return FSS_OK;
}
int fss_stop(fss_service *s,uint32_t lease) {
    if(!owns(s,lease)) return FSS_STALE;
    s->owner=0; s->storage=0; s->count=s->read=s->slots=0;
    return FSS_OK;
}
int fss_push(fss_service *s,uint32_t lease,uint32_t first,const int16_t *data,
             uint16_t frames) {
    if(!owns(s,lease)) return FSS_STALE;
    if(!data||frames!=s->config.frames||first<s->next_frame||
       first>UINT32_MAX-frames) return FSS_INVALID;
    s->lost_frames+=first-s->next_frame;
    s->next_frame=first+frames;
    if(s->count==s->slots) {s->lost_frames+=frames;return FSS_DROPPED;}
    unsigned idx=s->read+s->count;
    if(idx>=s->slots) idx-=s->slots;
    unsigned n=frames*stride(&s->config);
    copy_words(s->storage+idx*n,data,n);
    s->meta[idx].first_frame=first;
    s->meta[idx].frames=frames;
    s->count++;
    return FSS_OK;
}
int fss_read(fss_service *s,uint32_t lease,fss_block *meta,
             int16_t *out,size_t words) {
    if(!owns(s,lease)) return FSS_STALE;
    if(!meta||!out||words<(size_t)s->config.frames*stride(&s->config))
        return FSS_INVALID;
    if(!s->count) return FSS_EMPTY;
    unsigned n=s->config.frames*stride(&s->config);
    copy_words(out,s->storage+s->read*n,n);
    meta->first_frame=s->meta[s->read].first_frame;
    meta->frames=s->meta[s->read].frames;
    meta->gap_frames=meta->first_frame-s->delivered_frames;
    meta->flags=meta->gap_frames?FSS_GAP:0;
    s->delivered_frames=meta->first_frame+meta->frames;
    if(++s->read==s->slots) s->read=0;
    s->count--;
    return FSS_OK;
}
