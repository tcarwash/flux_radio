/* SPDX-License-Identifier: MIT */
#include "flux_scheduler.h"

static int reached(uint32_t now,uint32_t when) {
    return (int32_t)(now-when)>=0;
}
static void inc(uint32_t *v,uint32_t n) {
    *v=UINT32_MAX-*v<n?UINT32_MAX:*v+n;
}
int flux_scheduler_init(flux_scheduler_t *s,flux_task_t *tasks,uint8_t count,uint32_t now) {
    if(!s || !tasks || !count || count>FLUX_SCHED_MAX_TASKS) return 0;
    for(unsigned i=0;i<count;++i) {
        flux_task_t *t=&tasks[i];
        if(!t->run || !t->worst_us || t->worst_us>INT32_MAX ||
           t->period_us>INT32_MAX || (t->period_us && t->worst_us>t->period_us)) return 0;
    }
    s->tasks=tasks;s->count=count;s->cursor=0;
    for(unsigned i=0;i<count;++i) {
        flux_task_t *t=&tasks[i];
        t->release=now;t->runs=t->misses=t->overruns=t->max_response_us=0;
    }
    return 1;
}
flux_dispatch_t flux_scheduler_step(flux_scheduler_t *s,uint32_t (*clock)(void *),void *ctx) {
    flux_dispatch_t r={0};
    if(!s || !s->tasks || !s->count || !clock) {r.error=-1;return r;}
    uint32_t now=clock(ctx), slack=INT32_MAX, deadline=INT32_MAX;
    int selected=-1;
    for(unsigned i=0;i<s->count;++i) {
        flux_task_t *t=&s->tasks[i];
        if(!t->period_us) continue;
        if(reached(now,t->release)) {
            uint32_t expired=(now-t->release)/t->period_us;
            inc(&t->misses,expired);
            t->release+=expired*t->period_us;
            uint32_t left=t->period_us-(now-t->release);
            if(t->ready && !t->ready(t->ctx)) {
                /* No work at this release: skip it, not a deadline miss. */
                t->release+=t->period_us;
                if(left<slack) slack=left;
            } else if(selected<0 || left<deadline) {
                selected=(int)i;deadline=left;
            }
        } else {
            uint32_t left=t->release-now;
            if(left<slack) slack=left;
        }
    }
    if(selected<0) {
        for(unsigned n=0;n<s->count;++n) {
            unsigned i=(s->cursor+n)%s->count;
            flux_task_t *t=&s->tasks[i];
            if(!t->period_us && t->worst_us<=slack &&
               (!t->ready || t->ready(t->ctx))) { selected=(int)i;break; }
        }
    }
    if(selected<0) {r.idle_us=slack;return r;}
    flux_task_t *t=&s->tasks[selected];
    /* Recheck time after scanning ready callbacks; never start best effort
     * on stale slack. Periodic jobs are dispatched even if already late. */
    uint32_t start=clock(ctx);
    if(!t->period_us && (start-now>slack || t->worst_us>slack-(start-now))) return r;
    r.ran=1;r.task=(uint8_t)selected;
    r.error=t->run(t->ctx);
    uint32_t end=clock(ctx), elapsed=end-start;
    inc(&t->runs,1);
    if(elapsed>t->worst_us) {inc(&t->overruns,1);r.overrun=1;}
    if(t->period_us) {
        uint32_t response=end-t->release;
        if(response>t->max_response_us) t->max_response_us=response;
        if(response>t->period_us || r.error<0) inc(&t->misses,1);
        t->release+=t->period_us;
    } else s->cursor=(uint8_t)((selected+1)%s->count);
    return r;
}
