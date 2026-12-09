/* Common acquisition observation statistics without real hardware. */
#include <assert.h>
#include <stdio.h>
#include "c/common/flux_acquisition_evidence.h"
int main(void) {
    flux_evidence_t s;
    flux_evidence_reset(&s);
    assert(!flux_evidence_valid(&s));
    for(unsigned i=0;i<32;i++) assert(flux_evidence_add(&s,(uint16_t)(100+i%4)));
    assert(flux_evidence_valid(&s));
    assert(s.count==32 && s.min==100 && s.max==103);
    assert(s.changes==31);
    assert(s.sum==32u*100u+16u*3u);
    flux_evidence_reset(&s);
    for(unsigned i=0;i<64;i++) assert(flux_evidence_add(&s,4095));
    assert(!flux_evidence_add(&s,3) && s.count==64 && s.changes==0);
    assert(flux_evidence_valid(&s));
    flux_evidence_reset(&s);
    assert(flux_evidence_add(&s,0) && s.min==0 && s.max==0);
    puts("bounded evidence statistics passed");
    return 0;
}
