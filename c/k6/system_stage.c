/* SPDX-License-Identifier: MIT */
#include "system_stage.h"
static unsigned word(const uint8_t *p){return (unsigned)p[0]|(unsigned)p[1]<<8|(unsigned)p[2]<<16|(unsigned)p[3]<<24;}
void kst_abort(kst_t *s){if(s){s->state=0;s->total=s->next=s->serial=0;s->slot=0;s->fl=0;}}
int kst_begin(kst_t *s,const kl_flash_t *fl,unsigned total){
  uint8_t b[64];if(!s)return KL_BAD_HDR;kst_abort(s);
  if(!fl||!fl->read||!fl->prog||!fl->erase||total<36||total>KST_MAX)return KL_BAD_HDR;
  for(unsigned a=KS_STAGE_BASE;a<KS_END;a+=4096){
    if(fl->erase(a))return KL_IO;
    for(unsigned off=0;off<4096;off+=sizeof b){if(fl->read(a+off,b,sizeof b))return KL_IO;for(unsigned i=0;i<sizeof b;i++)if(b[i]!=255)return KL_VERIFY;}
  }
  s->fl=fl;s->total=total;s->state=1;return 0;
}
int kst_append(kst_t *s,unsigned off,const void *data,unsigned n){
  const uint8_t *p=data;uint8_t b[64];
  if(!s||s->state!=1||!p||!n||n>sizeof b||off!=s->next||n>s->total-off)return KL_BAD_HDR;
  while(n){unsigned m=256-(off&255);if(m>n)m=n;
    if(s->fl->prog(KS_STAGE_BASE+off,p,m)||s->fl->read(KS_STAGE_BASE+off,b,m)){kst_abort(s);return KL_IO;}
    for(unsigned i=0;i<m;i++)if(b[i]!=p[i]){kst_abort(s);return KL_VERIFY;}
    off+=m;p+=m;n-=m;
  }
  s->next=off;return (int)off;
}
static int read_image(void *ctx,unsigned off,void *dst,unsigned n){
  kst_t *s=ctx;if(off>s->total||n>s->total-off)return KL_BAD_HDR;
  return s->fl->read(KS_STAGE_BASE+off,dst,n);
}
int kst_verify(kst_t *s,unsigned highwater){
  uint8_t h[16];unsigned code,serial;int r;
  if(!s||s->state!=1||s->next!=s->total)return KL_BAD_HDR;
  if(read_image(s,0,h,sizeof h)){kst_abort(s);return KL_IO;}
  code=h[4]|(unsigned)h[5]<<8;serial=word(h+8);
  if(word(h)!=(0x004d364bu|((unsigned)KM_ABI<<24))||code+24!=s->total||code<12||code>8192||h[6]||h[7]||h[12]!=1||h[13]!=0x15||h[14]||!(h[15]<=8||(h[15]>=16&&h[15]<32))){kst_abort(s);return KL_BAD_HDR;}
  if(serial<=highwater){kst_abort(s);return KM_OLD;}
  r=km_tag_check_reader(read_image,s,code);if(r){kst_abort(s);return r;}
  s->serial=serial;s->slot=h[15];s->state=2;return (int)code;
}
int kst_read(kst_t *s,unsigned off,void *dst,unsigned n){
  if(!s||s->state!=2||!dst||n>64||off>s->total-24||n>s->total-24-off)return KL_BAD_HDR;
  if(!n)return 0;
  if(read_image(s,16+off,dst,n)){kst_abort(s);return KL_IO;}return 0;
}
