#include "sample_capture.h"
#ifdef FSC_TARGET_TEST
#define assert(x) do { if (!(x)) __builtin_trap(); } while (0)
#else
#include <assert.h>
#include <stdio.h>
#endif
typedef struct {
    unsigned busy, dirty_open, active, fail_poll, fail_close, opens, closes, polls;
    uint32_t next,due;
} fake;
static int open_fake(void *p,const fss_config *cfg) {
    fake *f=p;
    if(f->busy||f->active) return FSS_BUSY;
    if(cfg->format!=FSS_PCM16||cfg->rate_hz!=8000) return FSS_UNAVAILABLE;
    f->active=1;f->opens++;f->next=0;f->due=0;return f->dirty_open?FSC_QUARANTINED:0;
}
static int poll_fake(void *p,uint32_t *first,int16_t *out,uint16_t n) {
    fake *f=p;assert(f->active);f->polls++;
    if(f->fail_poll) return FSC_IO;
    if(!f->due) return FSS_EMPTY;
    f->due--;*first=f->next;f->next+=n;
    for(unsigned i=0;i<n;i++)out[i]=(int16_t)((*first+i)&1023u);
    return 0;
}
static int close_fake(void *p) {
    fake *f=p;
    if(f->fail_close) return FSC_IO;
    assert(f->active);f->active=0;f->closes++;return 0;
}
static const fsc_ops ops={open_fake,poll_fake,close_fake};
int main(void) {
    fsc_capture c={0}; fake f={0};
    fss_config cfg={8000,80,FSS_PCM16,1};
    int16_t q[320],tmp[80],out[80];fss_block m;uint32_t a=0,b=0;
    assert(fsc_open(&c,0,&f,1,&cfg,q,320,4,&a)==FSS_UNAVAILABLE);
    f.busy=1;
    assert(fsc_open(&c,&ops,&f,1,&cfg,q,320,4,&a)==FSS_BUSY&&!c.queue.owner);
    f.busy=0;
    assert(fsc_open(&c,&ops,&f,1,&cfg,q,320,4,&a)==0&&f.active);
    assert(fsc_open(&c,&ops,&f,2,&cfg,q,320,4,&b)==FSS_BUSY);
    assert(fsc_pump(&c,a,tmp,79)==FSS_INVALID&&!f.polls);
    assert(fsc_pump(&c,a,tmp,80)==FSS_EMPTY);
    /* 5 simulated seconds, one 80-frame block per 10 ms. UI serviced between polls. */
    unsigned ui=0;
    for(unsigned j=0;j<500;j++){
        f.due++;assert(fsc_pump(&c,a,tmp,80)==0);
        assert(fss_read(&c.queue,a,&m,out,80)==0&&m.first_frame==j*80&&!m.flags);
        assert(out[0]==(int16_t)((j*80)&1023u));ui++;
    }
    assert(ui==500&&c.queue.lost_frames==0);
    /* Consumer stalled for 60 ms; queue retains oldest, flags later gap. */
    for(unsigned j=0;j<6;j++){f.due++;assert(fsc_pump(&c,a,tmp,80)==(j<4?0:FSS_DROPPED));}
    for(unsigned j=0;j<4;j++)assert(fss_read(&c.queue,a,&m,out,80)==0&&!m.flags);
    f.next+=40;f.due++;assert(fsc_pump(&c,a,tmp,80)==0);
    assert(fss_read(&c.queue,a,&m,out,80)==0&&m.gap_frames==200&&m.flags==FSS_GAP);
    assert(fsc_revoke(&c,2)==FSC_DENIED&&f.active);
    f.fail_close=1;assert(fsc_revoke(&c,1)==FSC_IO&&c.state==FSC_FAULT&&c.queue.storage==q);
    assert(fsc_pump(&c,a,tmp,80)==FSC_IO);
    assert(fsc_open(&c,&ops,&f,2,&cfg,q,320,4,&b)==FSS_BUSY);
    f.fail_close=0;assert(fsc_revoke(&c,1)==0&&!f.active&&!c.queue.storage);
    assert(fsc_open(&c,&ops,&f,2,&cfg,q,320,4,&b)==0&&b!=a);
    assert(fsc_pump(&c,a,tmp,80)==FSS_STALE);
    f.fail_poll=1;assert(fsc_pump(&c,b,tmp,80)==FSC_IO&&!f.active&&c.state==FSC_IDLE);
    assert(f.opens==2&&f.closes==2);
    f.fail_poll=0;f.dirty_open=1;f.fail_close=1;
    assert(fsc_open(&c,&ops,&f,3,&cfg,q,320,4,&b)==FSC_QUARANTINED);
    assert(c.state==FSC_FAULT&&c.queue.storage==q&&f.active);
    assert(fsc_pump(&c,b,tmp,80)==FSC_IO);
    assert(fsc_revoke(&c,3)==FSC_IO&&c.queue.storage==q);
    f.fail_close=0;assert(fsc_revoke(&c,3)==0&&!f.active&&!c.queue.storage);
    #ifndef FSC_TARGET_TEST
    printf("PASS: 500 simulated UI ticks, 40000 continuous frames, gap/overload, revoke, failure rollback\n");
    #endif
    return 0;
}
