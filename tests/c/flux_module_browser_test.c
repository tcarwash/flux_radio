#include "c/common/flux_module_browser.h"
#include <assert.h>
#include <stdio.h>

static void check(const flux_module_browser_t*b){
    assert(b->count);
    assert(b->selected<b->count);
    assert(b->first<=b->selected);
    assert((unsigned)b->selected<(unsigned)b->first+b->rows);
    assert(flux_module_browser_visible(b)<=b->rows);
    assert((unsigned)b->first+flux_module_browser_visible(b)<=b->count);
}
int main(void){
    flux_module_browser_t b;
    uint8_t ids[255];
    for(unsigned i=0;i<255;i++)ids[i]=(uint8_t)i;
    flux_module_browser_init(&b,0,8);
    assert(flux_module_browser_id(&b,ids)==255);
    assert(!flux_module_browser_key(&b,FLUX_KEY_UP));
    assert(!flux_module_browser_visible(&b));
    flux_module_browser_init(&b,10,0);
    assert(!flux_module_browser_key(&b,FLUX_KEY_DOWN));
    assert(flux_module_browser_id(&b,ids)==255);
    assert(!flux_module_browser_visible(&b));
    for(unsigned count=1;count<=255;count++)
        for(unsigned rows=1;rows<=8;rows++){
            flux_module_browser_init(&b,count,rows);
            for(unsigned i=0;i<count*2;i++){
                check(&b);
                assert(flux_module_browser_id(&b,ids)==i%count);
                assert(!flux_module_browser_key(&b,FLUX_KEY_MENU));
                assert(flux_module_browser_key(&b,FLUX_KEY_DOWN)==(count>1));
            }
            for(unsigned i=0;i<count*2;i++){
                check(&b);
                assert(flux_module_browser_key(&b,FLUX_KEY_UP)==(count>1));
                assert(flux_module_browser_id(&b,ids)==count-1-i%count);
            }
        }
    const uint8_t sparse[]={0,17,32,100,253,254};
    flux_module_browser_init(&b,6,4);
    assert(flux_module_browser_key(&b,FLUX_KEY_UP));
    assert(flux_module_browser_id(&b,sparse)==254);
    assert(b.first==2);
    assert(flux_module_browser_launch(&b,sparse,(flux_key_event_t){FLUX_KEY_PRESS,FLUX_KEY_MENU})==254);
    assert(flux_module_browser_launch(&b,sparse,(flux_key_event_t){FLUX_KEY_REPEAT,FLUX_KEY_MENU})==255);
    assert(flux_module_browser_launch(&b,sparse,(flux_key_event_t){FLUX_KEY_RELEASE,FLUX_KEY_MENU})==255);
    assert(flux_module_browser_launch(&b,0,(flux_key_event_t){FLUX_KEY_PRESS,FLUX_KEY_MENU})==255);
    assert(flux_module_browser_key(&b,FLUX_KEY_DOWN));
    assert(flux_module_browser_id(&b,sparse)==0);
    assert(b.first==0);
    puts("portable browser navigation: all counts, wrap and sparse IDs passed");
    return 0;
}
