/* SPDX-License-Identifier: MIT */
#include <assert.h>
#include "../../c/common/flux_resources.h"

int main(void)
{
    flux_resource_plan_t p;
    assert(flux_resource_plan(512,256,8,96,48,3,&p));
    assert(p.display_ok && p.sweep_ok && p.tile_rows==1 && p.history_rows==1);
    assert(p.tile_bytes==256 && p.trace_bytes==96 && p.history_bytes==96 && p.free_bytes==64);
    assert(flux_resource_plan(57344,256,8,96,48,3,&p));
    assert(p.tile_rows==8 && p.history_rows==48 && p.free_bytes==50592);
    assert(flux_resource_plan(351,256,8,96,48,3,&p));
    assert(p.display_ok && !p.sweep_ok && p.free_bytes==95);
    assert(flux_resource_plan(255,256,8,96,48,3,&p));
    assert(!p.display_ok && !p.sweep_ok && p.free_bytes==255);
    assert(flux_resource_plan(10000,256,8,96,48,1,&p));
    assert(p.sweep_ok && !p.history_rows);
    assert(flux_resource_plan(10000,256,8,96,48,0,&p));
    assert(!p.sweep_ok && !p.history_rows);
    assert(!flux_resource_plan(100,0,8,96,48,3,&p));
    assert(!flux_resource_plan(100,10,8,96,48,4,&p));
    /* Exhaustive small budgets: allocation never exceeds available RAM. */
    for (uint32_t n=0;n<10000;++n) {
        assert(flux_resource_plan(n,256,8,96,48,3,&p));
        assert(p.tile_bytes+p.trace_bytes+p.history_bytes+p.free_bytes==n);
        assert(p.tile_rows<=8 && p.history_rows<=48);
    }
    assert(flux_resource_plan(UINT32_MAX,UINT32_MAX,65535,65535,65535,3,&p));
    assert(p.tile_bytes==UINT32_MAX && p.free_bytes==0);
    return 0;
}
