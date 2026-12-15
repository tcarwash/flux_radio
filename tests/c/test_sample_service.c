#include "sample_service.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
    fss_service s={0};
    fss_config c={8000,80,FSS_PCM16,1};
    int16_t buf[640],in[160],out[160];
    uint32_t a=0,b=0; fss_block m;
    for(int i=0;i<160;i++) in[i]=(int16_t)(i-80);
    assert(fss_start(&s,1,&c,buf,159,2,&a)==FSS_INVALID);
    assert(fss_start(&s,1,&c,buf,160,2,&a)==0);
    assert(fss_start(&s,2,&c,buf,160,2,&b)==FSS_BUSY);
    assert(fss_read(&s,a,&m,out,80)==FSS_EMPTY);
    assert(fss_push(&s,a,0,in,80)==0);
    assert(fss_push(&s,a,80,in,80)==0);
    assert(fss_push(&s,a,160,in,80)==FSS_DROPPED);
    assert(fss_read(&s,a,&m,out,79)==FSS_INVALID);
    assert(fss_read(&s,a,&m,out,80)==0 && m.first_frame==0 && !m.flags);
    for(int i=0;i<80;i++) assert(out[i]==in[i]);
    assert(fss_push(&s,a,260,in,80)==0);
    assert(fss_read(&s,a,&m,out,80)==0 && m.first_frame==80 && !m.flags);
    assert(fss_read(&s,a,&m,out,80)==0 && m.first_frame==260 && m.gap_frames==100 && m.flags==FSS_GAP);
    assert(s.lost_frames==100);
    assert(fss_push(&s,a,259,in,80)==FSS_INVALID);
    assert(fss_stop(&s,a+1)==FSS_STALE);
    assert(fss_stop(&s,a)==0 && !s.storage);
    assert(fss_push(&s,a,340,in,80)==FSS_STALE);
    c.format=FSS_IQ16;
    assert(fss_start(&s,2,&c,buf,640,4,&b)==0 && b!=a);
    assert(fss_read(&s,a,&m,out,160)==FSS_STALE);
    for(unsigned j=0;j<20;j++) {
        assert(fss_push(&s,b,j*80,in,80)==0);
        assert(fss_read(&s,b,&m,out,160)==0 && !m.flags);
        for(int i=0;i<160;i++) assert(out[i]==in[i]);
    }
    assert(fss_push(&s,b,UINT32_MAX-79,in,80)==FSS_INVALID);
    assert(fss_stop(&s,b)==0);
    s.generation=UINT32_MAX;
    assert(fss_start(&s,2,&c,buf,640,4,&b)==FSS_EXHAUSTED);
    printf("PASS: PCM/IQ, leases, FIFO wrap, gaps, full queue, validation, stop; host state %zu bytes\n",sizeof(s));
    return 0;
}
