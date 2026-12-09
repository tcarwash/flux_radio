/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include "../../c/common/flux_scheduler.h"
typedef struct { uint32_t now,cost; int ready,fail; } mock_t;
static uint32_t clock_us(void *p) {return ((mock_t*)p)->now;}
static int run(void *p) {mock_t *m=p;m->now+=m->cost;return m->fail;}
static int ready(void *p) {return ((mock_t*)p)->ready;}
int main(void) {
    mock_t m={.now=UINT32_MAX-50,.cost=20,.ready=1};
    flux_task_t t[]={
        {.ctx=&m,.run=run,.period_us=100,.worst_us=20},
        {.ctx=&m,.run=run,.period_us=250,.worst_us=20},
        {.ctx=&m,.run=run,.ready=ready,.worst_us=30},
        {.ctx=&m,.run=run,.ready=ready,.worst_us=30}
    };
    flux_scheduler_t s;
    assert(flux_scheduler_init(&s,t,4,m.now));
    assert(flux_scheduler_step(&s,clock_us,&m).task==0);
    assert(flux_scheduler_step(&s,clock_us,&m).task==1);
    m.cost=30;
    assert(flux_scheduler_step(&s,clock_us,&m).task==2);
    assert(flux_scheduler_step(&s,clock_us,&m).task==3);
    m.cost=20;
    assert(flux_scheduler_step(&s,clock_us,&m).task==0);
    m.ready=0;
    flux_dispatch_t r=flux_scheduler_step(&s,clock_us,&m);
    assert(!r.ran && r.idle_us==80);
    m.now+=r.idle_us+250;
    r=flux_scheduler_step(&s,clock_us,&m);
    assert(r.ran && r.task==0 && t[0].misses==2);
    assert(t[0].max_response_us==70);
    /* A callback that exceeds its declared bound is counted, even if its
     * deadline happens to survive. Faults are also deadline failures. */
    m.cost=40;m.fail=-3;
    r=flux_scheduler_step(&s,clock_us,&m);
    assert(r.ran && r.task==1 && r.overrun && r.error==-3);
    assert(t[1].overruns==1 && t[1].misses==1);
    assert(!flux_scheduler_init(&s,t,0,m.now));
    t[0].worst_us=101;
    assert(!flux_scheduler_init(&s,t,4,m.now));
    /* Expired releases are discarded, not replayed. */
    m.now=0;m.cost=10;m.fail=0;
    t[0].worst_us=10;
    assert(flux_scheduler_init(&s,t,1,m.now));
    m.now=1050;
    r=flux_scheduler_step(&s,clock_us,&m);
    assert(r.ran && t[0].misses==10 && t[0].runs==1);
    assert(!flux_scheduler_step(&s,clock_us,&m).ran);
    /* Two periodic jobs cannot both fit: deadline loss is observable. */
    m.now=0;m.cost=80;
    t[0].period_us=t[1].period_us=100;
    t[0].worst_us=t[1].worst_us=80;
    assert(flux_scheduler_init(&s,t,2,0));
    assert(flux_scheduler_step(&s,clock_us,&m).task==0);
    assert(flux_scheduler_step(&s,clock_us,&m).task==1);
    assert(t[1].misses==1 && t[1].max_response_us==160);
    return 0;
}
