#include "c/common/flux_explore_observe.h"
#define CHECK(x) do {if(!(x))return __LINE__;}while(0)
static ex_cand_t store[16];
static ex_t e;
static flux_ex_observer_t o;
static void reset(void){ex_init(&e,store,16);flux_ex_observer_init(&o);}
static int obs(uint32_t hz,uint32_t t,unsigned state){
    return flux_ex_observe(&o,&e,hz,t,state,-70);
}
int probe(void){
    const uint32_t hz=442000000u;
    reset();
    CHECK(!obs(hz,1000,FLUX_EX_PRESENT));
    CHECK(ex_find(&e,hz)&&ex_find(&e,hz)->overs==0);
    /* Adjacent peaks and same-time callbacks cannot inflate the count. */
    CHECK(!obs(hz+2500,1000,FLUX_EX_PRESENT));
    CHECK(o.track[0].positives==1);
    for(unsigned t=1250;t<=3000;t+=250)
        CHECK(!obs(hz+2500,t,FLUX_EX_PRESENT));
    CHECK(ex_find(&e,hz)->overs==0);
    CHECK(!obs(hz+2500,3250,FLUX_EX_ABSENT)); /* wrong anchor */
    CHECK(!obs(hz,3250,FLUX_EX_ABSENT));
    CHECK(!obs(hz,3250,FLUX_EX_ABSENT)); /* duplicate */
    CHECK(!obs(hz,3500,FLUX_EX_UNKNOWN)); /* breaks negative streak */
    CHECK(!obs(hz,3750,FLUX_EX_ABSENT));
    CHECK(obs(hz,4000,FLUX_EX_ABSENT)==1);
    CHECK(ex_find(&e,hz)->overs==1&&ex_find(&e,hz)->on_ms==2000);
    CHECK(!obs(hz,4250,FLUX_EX_ABSENT));
    /* Separate transmissions accumulate, not repeated scan frames. */
    for(unsigned i=0;i<2;i++){
        uint32_t t=6000+i*5000;
        CHECK(!obs(hz,t,FLUX_EX_PRESENT));
        CHECK(!obs(hz,t+1000,FLUX_EX_PRESENT));
        CHECK(!obs(hz,t+1250,FLUX_EX_ABSENT));
        CHECK(obs(hz,t+1500,FLUX_EX_ABSENT)==1);
    }
    CHECK(ex_find(&e,hz)->overs==3&&ex_find(&e,hz)->on_ms==4000);
    CHECK(ex_find(&e,hz)->score==5);
    /* Missing coverage expires rather than inventing an end. */
    reset();
    CHECK(!obs(hz,10,FLUX_EX_PRESENT));
    CHECK(!obs(hz,1000,FLUX_EX_PRESENT));
    flux_ex_observer_expire(&o,5000);
    CHECK(!obs(hz,5100,FLUX_EX_ABSENT));
    CHECK(!obs(hz,5200,FLUX_EX_ABSENT));
    CHECK(ex_find(&e,hz)->overs==0);
    /* Single hit never becomes a measured over. */
    CHECK(!obs(hz,6000,FLUX_EX_PRESENT));
    CHECK(!obs(hz,6100,FLUX_EX_ABSENT));
    CHECK(!obs(hz,6200,FLUX_EX_ABSENT));
    CHECK(ex_find(&e,hz)->overs==0);
    /* Wrap-safe timestamps; stale callback ignored. */
    reset();
    CHECK(!obs(hz,0xffffff00u,FLUX_EX_PRESENT));
    CHECK(!obs(hz,0xffffff80u,FLUX_EX_PRESENT));
    CHECK(!obs(hz,0xffffff40u,FLUX_EX_PRESENT));
    CHECK(!obs(hz,0x100u,FLUX_EX_PRESENT));
    CHECK(!obs(hz,0x200u,FLUX_EX_ABSENT));
    CHECK(obs(hz,0x300u,FLUX_EX_ABSENT)==1);
    CHECK(ex_find(&e,hz)->overs==1&&ex_find(&e,hz)->on_ms==512);
    /* Full workspace does not evict still-active tracks. */
    reset();
    for(unsigned i=0;i<FLUX_EX_OBS_SLOTS;i++)
        CHECK(!obs(hz+25000*i,1000,FLUX_EX_PRESENT));
    CHECK(!obs(hz+25000*FLUX_EX_OBS_SLOTS,1001,FLUX_EX_PRESENT));
    CHECK(e.n==FLUX_EX_OBS_SLOTS);
    flux_ex_observer_init(&o); /* app exits, no end synthesized */
    for(unsigned i=0;i<e.n;i++)CHECK(!e.c[i].overs);
    CHECK(!obs(hz,2000,FLUX_EX_ABSENT));
    return 0;
}
#ifndef BARE_METAL
int main(void){return probe();}
#endif
