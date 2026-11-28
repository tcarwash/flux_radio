/* Experimental, opt-in authenticated Designer theme-scoped reader.
 *
 * No new API slots. Manifest is seeded by the host in existing API2 scratch
 * only for an authenticated K6_ACTION(36) run of this exact signed helper.
 * The host independently bounds fl_read; this descriptor is not a capability.
 * No SPI writes and no radio TX.
 *
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 6
#define K6_MODULE_OPT z
#include "k6ui.h"
#include "k6_theme_parser.c"

K6_MODULE_NAME("DESIGNER SPI");
K6_ACTION(36);
#define USER_BASE 0x110000u
#define USER_END  0x190000u

__attribute__((noinline)) void __aeabi_memclr4(void *d,unsigned n) {
  uint8_t *p=(uint8_t*)d;while(n--)*p++=0;
}
__attribute__((noinline)) void __aeabi_memcpy(void *d,const void *s,unsigned n) {
  uint8_t *p=(uint8_t*)d;const uint8_t *q=(const uint8_t*)s;
  while(n--)*p++=*q++;
}
uint32_t k6_crc32(uint32_t crc,const uint8_t *p,size_t n) {
  crc=~crc;
  for(size_t i=0;i<n;i++){
    crc^=p[i];
    for(unsigned j=0;j<8;j++)crc=(crc>>1)^(0xEDB88320u & (0u-(crc&1u)));
  }
  return ~crc;
}

typedef struct {
  const k6_api_t *api;
  uint32_t base;
  uint16_t length;
} slice_t;
static int read_checked(void *context,uint16_t off,uint8_t *out,uint16_t n){
  const slice_t *s=(const slice_t *)context;
  if(!s||!out||!n||off>=s->length||n>s->length-off)return 0;
  if(s->base<USER_BASE||s->base>=USER_END||s->length>USER_END-s->base)
    return 0;
  return s->api->fl_read(s->base+off,out,n)==0;
}
int k6_main(const k6_api_t *api) {
  ui_t ui;
  uint32_t cap=0;
  uint8_t *m;
  k6theme_result_t t;
  slice_t slice;
  uint8_t name[15]={0};
  char line[UI_COLS+1],*p;
  int ok;
  if(!api || api->abi!=1 || api->level<6)return -3;
  ui_begin(&ui,api,"DESIGNER SPI","SCOPED THEME");
  ui_release(&ui);
  m=(uint8_t*)api->scratch(&cap);
  if(!m||cap<12||m[0]!='K'||m[1]!='6'||m[2]!='T'||m[3]!='L'||
     m[4]!=1 || m[5]>=32 || (m[5]>8 && m[5]<16)) {
     ui_text(&ui,1,"NO THEME LEASE");
     ui_now(&ui);
     api->say("THEME LEASE DENIED");
     return -6;
  }
  slice.api=api;
  slice.length=le16(m+6);
  slice.base=le32(m+8);
  if(slice.length<35||slice.length>8192||slice.base<USER_BASE||
     slice.base>=USER_END||slice.length>USER_END-slice.base) {
     ui_text(&ui,1,"BAD LEASE BOUNDS");ui_now(&ui);
     return -7;
  }
  /* Verify the host enforces the physical object boundary, independent
   * of this untrusted manifest (which is only a locator, not authority). */
  {uint8_t probe=0;
   if((slice.base!=USER_BASE && api->fl_read(USER_BASE,&probe,1)==0) ||
      (slice.base!=USER_BASE+8192u && api->fl_read(USER_BASE+8192u,&probe,1)==0) ||
      api->fl_read(slice.base-1,&probe,1)==0 ||
      api->fl_read(slice.base+slice.length,&probe,1)==0 ||
      api->fl_read(slice.base+slice.length-1,&probe,2)==0) {
       ui_text(&ui,1,"LEASE SCOPE ESCAPE");
       ui_now(&ui);
       api->say("THEME LEASE ESCAPE");
       return -9;
   }
  }
  ok=k6theme_open(read_checked,&slice,&t);
  p=ui_put(line,"SLOT ");p=ui_dec(p,m[5],1);
  p=ui_put(p,ok?" VALID":" INVALID");
  ui_text(&ui,1,line);
  if(!ok) {
     ui_text(&ui,2,"BAD THEME / SPI DENY");
     ui_now(&ui);
     api->say("THEME LEASE INVALID");
     return -8;
  }
  if(t.name_len && read_checked(&slice,t.name_offset,name,t.name_len))
    name[t.name_len]=0;
  p=ui_put(line,"THEME ");
  for(unsigned i=0;i<14&&name[i]&&p<line+UI_COLS;i++) *p++=(char)name[i];
  *p=0;ui_text(&ui,2,line);
  p=ui_put(line,"FONT ");p=ui_dec(p,t.font,1);
  p=ui_put(p," LAYERS ");
  for(unsigned i=0;i<3;i++) *p++=(char)('0'+t.layers[i].kind);
  *p=0;ui_text(&ui,3,line);
  ui_text(&ui,4,"READONLY / NO TX");
  ui_text(&ui,5,"X RETURN TO VFO");
  ui_now(&ui);
  api->say("THEME LEASE VALID");
  return 36;
}
