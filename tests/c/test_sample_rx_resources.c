#include "sample_rx_resources.h"
#ifdef GRX_TARGET_TEST
#define assert(x) do { if (!(x)) __builtin_trap(); } while(0)
#else
#include <assert.h>
#endif
typedef struct {unsigned held,claims,releases;int deny,dirty,fail_release;} fake;
static int claim(void *p,unsigned r){
    fake *f=p;assert(f->held==(1u<<r)-1);
    f->claims++;
    if((int)r==f->deny)return SRX_BUSY;
    f->held|=1u<<r;
    if((int)r==f->dirty)return SRX_QUARANTINED;
    return 0;
}
static int release(void *p,unsigned r){
    fake *f=p;assert(f->held==(1u<<(r+1))-1);
    f->releases++;
    if((int)r==f->fail_release)return SRX_IO;
    f->held&=~(1u<<r);return 0;
}
static const srx_ops ops={claim,release};
int main(void){
    srx_lease s={0};fake f={0,0,0,-1,-1,-1};
    for(int r=0;r<SRX_COUNT;r++){
        f.deny=r;
        assert(srx_open(&s,&ops,&f)==SRX_BUSY&&!s.held&&!f.held);
    }
    f.deny=-1;
    assert(srx_open(&s,&ops,&f)==0&&s.held==31&&f.held==31);
    assert(srx_open(&s,&ops,&f)==SRX_BUSY);
    f.fail_release=SRX_DMA;
    assert(srx_close(&s,&ops,&f)==SRX_QUARANTINED&&s.held==31&&s.fault);
    assert(srx_open(&s,&ops,&f)==SRX_BUSY);
    f.fail_release=SRX_VECTOR;
    assert(srx_close(&s,&ops,&f)==SRX_QUARANTINED&&s.held==15&&f.held==15);
    f.fail_release=-1;
    assert(srx_close(&s,&ops,&f)==0&&!s.held&&!s.fault&&!f.held);
    assert(srx_close(&s,&ops,&f)==0);
    f.dirty=SRX_DMA;f.fail_release=SRX_DMA;
    assert(srx_open(&s,&ops,&f)==SRX_QUARANTINED&&s.held==31&&s.fault);
    f.fail_release=-1;
    assert(srx_close(&s,&ops,&f)==0&&!s.held&&!f.held);
    return 0;
}
