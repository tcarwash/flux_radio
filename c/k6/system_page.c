/* SPDX-License-Identifier: MIT */
#include "system_page.h"
#include "../common/lz4d.h"
static unsigned word(const uint8_t *p) {
  return (unsigned)p[0] | (unsigned)p[1]<<8 | (unsigned)p[2]<<16 | (unsigned)p[3]<<24;
}
int ks_validate(unsigned slot, uint8_t *dst, unsigned total,
                unsigned id, unsigned functions, const uint8_t build[8]) {
  unsigned n, i, table, base;
  if (slot!=0 || !dst || ((uintptr_t)dst&3) || !build || id==0 || id>255 || !functions || functions>255 || total<KM_HDR+KM_TAG || total>KL_SLOT_BYTES) return KL_BAD_HDR;
  n=total-KM_HDR-KM_TAG; table=8+4*functions;
  if (n<table+2+8) return KL_BAD_HDR;
  if (word(dst)!=(0x0053364bu | (unsigned)KM_ABI<<24) || (dst[4]|(unsigned)dst[5]<<8)!=n || dst[6] || dst[7] || dst[12]>KM_LEVEL || dst[13]!=(KM_F_LIB|KM_F_PAGE) || dst[14] || dst[15]!=slot) return KL_BAD_HDR;
  if (km_tag_check(dst,n)) return KL_BAD_TAG;
  dst+=KM_HDR; base=(unsigned)(uintptr_t)dst;
  if (word(dst)!=(0x504bu|id<<16|functions<<24) || word(dst+4)!=base) return KL_BAD_HDR;
  for(i=0;i<8;i++) if(dst[n-8+i]!=build[i]) return KL_BAD_HDR;
  for(i=0;i<functions;i++) {
    unsigned f=word(dst+8+4*i);
    if (!(f&1) || f-1<base+table || f-1>base+n-10) return KL_BAD_HDR;
  }
  return (int)n;
}

/* K6Z is a compressed K6S envelope, not a module flag.  The outer body
   is KP,id,functions,raw envelope length (LE16), LZ4 block, build ID.
   Keep the entire packed envelope in a disjoint tail of the lease:
   the installer can then persist it unchanged after validating the raw page.
   IQ page 19 keeps its existing dedicated DMA-tail layout and raw envelope. */
int ks_prepare(unsigned slot, uint8_t *dst, unsigned total, unsigned cap,
               unsigned id, unsigned functions, const uint8_t build[8]) {
  unsigned raw,n,i;
  uint8_t *src;
  if(!dst || !build || total>cap || total<46 || ((uintptr_t)dst&3))return KL_BAD_HDR;
  if(dst[2]!='Z')return ks_validate(slot,dst,total,id,functions,build);
  if(slot || id==19 || !id || id>255 || !functions || functions>255 ||
     word(dst)!=0x015a364bu || (dst[4]|(unsigned)dst[5]<<8)!=total-KM_HDR-KM_TAG ||
     dst[6] || dst[7] || dst[12]>KM_LEVEL || dst[13]!=(KM_F_LIB|KM_F_PAGE) ||
     dst[14] || dst[15] || word(dst+16)!=(0x504bu|id<<16|functions<<24))return KL_BAD_HDR;
  raw=dst[20]|(unsigned)dst[21]<<8;
  if(raw<46 || raw>cap-total || raw>8192)return KL_BAD_HDR;
  n=total-38;
  if(!n || km_tag_check(dst,total-KM_HDR-KM_TAG))return KL_BAD_TAG;
  for(i=0;i<8;i++)if(dst[total-16+i]!=build[i])return KL_BAD_HDR;
  src=dst+cap-total;
  for(i=total;i;i--)src[i-1]=dst[i-1];
  if(lz4d(src+22,n,dst,raw)!=(int)raw)return KL_BAD_HDR;
  return ks_validate(slot,dst,raw,id,functions,build);
}

/* Directory stores absolute SPI address and image length. Erased entries fail bounds. */
int ks_entry(const uint8_t h[12],const uint8_t e[8],const uint8_t build[8],unsigned cap){
  unsigned addr=word(e),n=word(e+4);
  if(word(h)!=KS_DIRECTORY_MAGIC || word(h+4)!=word(build) || word(h+8)!=word(build+4))return KL_BAD_HDR;
  if(addr<KS_PAYLOAD || addr>=KS_END || (addr&3) || n<46 || n>cap || n>KS_END-addr)return KL_BAD_HDR;
  return (int)n;
}
int ks_load(unsigned slot,const kl_flash_t *fl,uint8_t *dst,unsigned cap,unsigned id,unsigned functions,const uint8_t build[8]){
  uint8_t h[12],e[8];int n;
  if(slot!=0 || !id || id>KS_MAX_ID || !fl || !fl->read || !dst || !build)return KL_BAD_HDR;
  if(fl->read(KS_BASE,h,12)||fl->read(KS_BASE+16+8*id,e,8))return KL_IO;
  n=ks_entry(h,e,build,cap);if(n<0)return n;
  if(fl->read(word(e),dst,(unsigned)n))return KL_IO;
  return ks_prepare(0,dst,(unsigned)n,cap,id,functions,build);
}
