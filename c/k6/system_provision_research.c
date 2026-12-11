/* Research-only transaction. Directory is inactive from begin to finish.
 * Reconnect/retry after interruption starts again at begin, not a stale offset.
 * The caller supplies the compiled build identity and exclusive flash lease. */
#include "system_provision_research.h"

static int ready(const kl_flash_t *f) {
    return f && f->read && f->prog && f->erase;
}

static int write_checked(const kl_flash_t *f, uint32_t addr, const uint8_t *p, unsigned n) {
    uint8_t buf[64];
    while(n) {
        unsigned k=KL_PAGE-(addr&(KL_PAGE-1));
        if(k>sizeof buf) k=sizeof buf;
        if(k>n) k=n;
        if(f->prog(addr,p,k) || f->read(addr,buf,k)) return KL_IO;
        for(unsigned i=0;i<k;i++) if(buf[i]!=p[i]) return KL_VERIFY;
        addr+=k;p+=k;n-=k;
    }
    return 0;
}
static void put32(uint8_t *p,uint32_t x) {
    for(unsigned i=0;i<4;i++) p[i]=(uint8_t)(x>>(8*i));
}

int ks_provision_begin(ks_provision_t *s,const kl_flash_t *f,uint32_t arena,const uint8_t build[8]) {
    uint8_t buf[64];
    if(!s || !ready(f) || !build || arena<0x20000000u ||
       arena>0x20008000u-11776u || (arena&3)) return KL_BAD_HDR;
    s->active=0;
    if(f->erase(KS_BASE)) return KL_IO;
    /* Directory must be fully erased, not just magic invalidated. */
    for(unsigned at=0;at<KL_SECTOR;at+=sizeof buf) {
        if(f->read(KS_BASE+at,buf,sizeof buf)) return KL_IO;
        for(unsigned i=0;i<sizeof buf;i++) if(buf[i]!=255) return KL_VERIFY;
    }
    s->next_address=s->erased_until=KS_PAYLOAD;
    s->arena=arena;
    for(unsigned i=0;i<8;i++)s->build[i]=build[i];
    s->next_index=0;s->active=1;
    return 0;
}

int ks_provision_page(ks_provision_t *s,const kl_flash_t *f,const uint8_t *page,
                      unsigned size) {
    /* Fixed registry for the protected five-page profile. */
    static const uint8_t ids[]={18,20,21,22,23};
    static const uint16_t off[]={0,0,8044,7664,0};
    static const uint16_t cap[]={2048,2048,2048,3072,4096};
    uint8_t e[8];
    if(!s || !s->active || !ready(f) || s->next_index>=5) return KL_BAD_HDR;
    unsigned i=s->next_index;
    uint32_t pos=s->next_address;
    if(size>cap[i] || pos<KS_PAYLOAD || pos>=KS_STAGE_BASE ||
       size>KS_STAGE_BASE-pos) return KL_BAD_HDR;
    int r=ks_validate_at(0,page,size,ids[i],i==0?2:1,s->build,s->arena+off[i]);
    if(r<0) return r;
    /* No malformed page changes flash. I/O failure poisons this transaction. */
    s->active=0;
    while(s->erased_until<pos+size) {
        if(f->erase(s->erased_until)) return KL_IO;
        s->erased_until+=KL_SECTOR;
    }
    r=write_checked(f,pos,page,size);if(r<0)return r;
    put32(e,pos);put32(e+4,size);
    r=write_checked(f,KS_BASE+16u+8u*ids[i],e,sizeof e);if(r<0)return r;
    s->next_address=pos+((size+3u)&~3u);s->next_index++;s->active=1;
    return (int)size;
}

int ks_provision_finish(ks_provision_t *s,const kl_flash_t *f) {
    if(!s || !s->active || s->next_index!=5 || !ready(f)) return KL_BAD_HDR;
    s->active=0;
    int r=write_checked(f,KS_BASE+4,s->build,8);if(r<0)return r;
    return write_checked(f,KS_BASE,(const uint8_t *)"KSD1",4);
}
