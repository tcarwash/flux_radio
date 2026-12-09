/* Full SURF legacy engine lives in Scan firmware; a small close-in I/Q UI
 * remains loadable. Existing zoom/peaks/repeater data remain in core SURF.
 * Receive only. No TX or CPU interrupt hooks. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 34
#define K6_MODULE_OPT z
#include "../surf_scan.h"
#include "../if_power_average.h"
#ifdef SURF_SCAN_TEST
K6_MODULE_NAME("SURF TEST");
#define SURF_RUN_FLAGS ((3u<<8)|1u)
#elif defined(SURF_SCAN_TEST_WIDE)
K6_MODULE_NAME("SURF WIDE");
#define SURF_RUN_FLAGS (3u<<8)
#else
K6_MODULE_NAME("SURF");
K6_ACTION(K6_ACTION_SURF_OPEN);
#define SURF_RUN_FLAGS 0u
#endif
#define ROWS 30
#define BAR0 6
#define AX 27
#define BARH (AX-BAR0)
#define WFN 21
#define NV 63
#define GPIO 0x48000400u
#define GPIOC 0x48000800u
#define GPIOF 0x48001400u
#define REG(a) (*(volatile uint32_t*)(uintptr_t)(a))
#define KEYROWS 0xe11u
typedef struct{
 union {
  struct {uint8_t bmp[ROWS*16],wf[WFN*16];};
  uint32_t calibration[128];
 };
 uint8_t lv[NV],reference_bins[128];
 uint32_t smooth[NV];
 unsigned wf_head,wf_count,view,miss,frames;
 uint32_t hold_since,next_rep;
 unsigned reference,have_reference,smooth_valid;
 int held;
} iq_ui_t;
static const char KEYS[24]={0,'A',0,'B','7','8','#','9','4','5','0','6','1','2','*','3','M','U','X','D','V','W',0,'N'};
static const uint8_t PINS[6]={0,0,4,10,11,9};
static void zero(uint8_t *p,unsigned n){while(n--)*p++=0;}
static uint32_t divu(uint32_t n,uint32_t d){
 uint32_t q=0,b=1;if(!d)return 0;
 while(d<n&&!(d&0x80000000u))d<<=1,b<<=1;
 while(b){if(n>=d)n-=d,q|=b;d>>=1;b>>=1;}
 return q;
}
static char *decimal(char *p,uint32_t n){
 static const uint32_t pow[]={1000000000u,100000000u,10000000u,1000000u,100000u,10000u,1000u,100u,10u,1u};
 unsigned seen=0;
 for(unsigned j=0;j<10;j++){
  unsigned k=0;while(n>=pow[j])n-=pow[j],k++;
  if(k||seen||j==9){*p++=(char)('0'+k);seen=1;}
 }
 return p;
}
static void pix(uint8_t *b,unsigned x,unsigned y){
 if(x<128&&y<ROWS)b[16*y+(x>>3)]|=(uint8_t)(0x80u>>(x&7));
}
static void pair(uint8_t *b,unsigned i,unsigned r){
 if(i<NV&&r<ROWS){pix(b,2*i,r);pix(b,2*i+1,r);}
}
static int key(const k6_api_t *api){
 int k=0;
 for(unsigned ph=0;ph<6&&!k;ph++){
  REG(GPIO+0x18)=KEYROWS;
  if(ph)REG(GPIO+0x28)=1u<<PINS[ph];
  api->delay_us(5);
  uint32_t c=REG(GPIOC+0x10),col;
  if(!(c&(1u<<13)))col=0;
  else if(!(c&(1u<<14)))col=1;
  else if(!(REG(GPIOF+0x10)&64u))col=2;
  else if(!(REG(GPIO+0x10)&(1u<<14)))col=3;
  else continue;
  k=KEYS[4*ph+col];
 }
 REG(GPIO+0x18)=KEYROWS;
 if(!k && api->level>=34 && api->scan_key)k=api->scan_key();
 return k;
}
static unsigned pos(const km_surf_zoom_t *c,uint32_t f,uint32_t span){
 uint32_t dist=f>c->hz?f-c->hz:c->hz-f;
 if(dist>span/2)return 64;
 unsigned d=divu(dist*62u,span);
 return f>=c->hz?31+d:31-d;
}
static void paint(iq_ui_t *u,const km_surf_zoom_t *c,unsigned span,unsigned floor){
 uint8_t *b=u->bmp;
 zero(b,ROWS*16);
 for(unsigned i=0;i<NV;i++){
  unsigned v=u->lv[i],delta=v>floor?v-floor:0;
  unsigned h=delta*2+1;
  if(h>BARH)h=BARH;
  if(!u->view)for(unsigned y=AX-h;y<AX;y++)pair(b,i,y);
  pair(b,i,AX);
 }
 if(u->view){
  for(unsigned age=0;age<u->wf_count;age++){
   unsigned row=u->wf_head+WFN-1-age; if(row>=WFN)row-=WFN;
   const uint8_t *h=u->wf+row*16;
   for(unsigned i=0;i<NV;i++){
    unsigned q=(h[i>>2]>>(6-2*(i&3)))&3u;
    if(q==3)pair(b,i,BAR0+age);
    else if(q==2)pix(b,2*i+((i+age)&1u),BAR0+age);
    else if(q==1&&!(age+i&3))pix(b,2*i,BAR0+age);
   }
  }
 }
 for(unsigned j=0;j<c->nrepeaters;j++){
  unsigned i=pos(c,c->repeaters[j],span);
  if(i<NV){pair(b,i,0);pair(b,i,1);}
 }
 for(unsigned j=0;j<c->npeaks;j++){
  const km_surf_peak_t *p=c->peaks+j;
  unsigned i;
  if(p->h&&!p->bad&&(i=pos(c,p->f,span))<NV)pair(b,i,3);
 }
 pix(b,62,AX+1);pix(b,63,AX+2);
 pix(b,63,4);pix(b,63,5);
}
static void add_history(iq_ui_t *u,unsigned floor){
 uint8_t *row=u->wf+16*u->wf_head;
 zero(row,16);
 for(unsigned i=0;i<NV;i++){
  unsigned delta=u->lv[i]>floor?u->lv[i]-floor:0;
  unsigned q=delta<2?0:delta<4?1:delta<7?2:3;
  row[i>>2]|=(uint8_t)(q<<(6-2*(i&3)));
 }
 if(++u->wf_head==WFN)u->wf_head=0;
 if(u->wf_count<WFN)u->wf_count++;
}
/* A wide FM/DSB carrier can occupy the whole display span.
 * Measuring the floor from that same frame normalizes the carrier away.
 * Learn from two off-channel candidates, choosing the quieter of the two,
 * then hold that reference across tuning until SURF-IQ is reopened. */
static void learn_quiet_reference(const k6_api_t *api,const km_surf_zoom_t *c,
                                  k6_if_scan_frame_t *f,iq_ui_t *u){
 const uint32_t jump=125000u;
 uint32_t candidates[2]={0,0};
 if(c->hz>c->lo+jump)candidates[0]=c->hz-jump;
 if(c->hz<c->hi-jump)candidates[1]=c->hz+jump;
 unsigned best=255;
 uint32_t *accum=u->calibration;
 for(unsigned j=0;j<2;j++){
  if(!candidates[j]||km_power_switch_off())continue;
  for(unsigned i=0;i<128;i++)accum[i]=0;
  api->tune(candidates[j],1);
  api->delay_us(90000);
  unsigned ok=0;
  for(unsigned n=0;n<8;n++){
   if(km_power_switch_off())break;
   if(api->scan_iq(f,sizeof(*f),8))continue;
   int exponent=k6_if_frame_exponent(f);
   if(exponent<0)continue;
   for(unsigned i=0;i<128;i++)
    accum[i]+=k6_if_power_q8(k6_if_bin_power(f->snapshot.fft[(64u-i)&127u]),(unsigned)exponent);
   ok++;
  }
  if(ok){
   unsigned total=0;
   for(unsigned i=12;i<116;i++)total+=k6_if_q8_level(divu(accum[i],ok));
   unsigned candidate=km_surf_quiet_floor(divu(total,104u));
   if(candidate<best){
    best=candidate;
    for(unsigned i=0;i<128;i++)
     u->reference_bins[i]=(uint8_t)k6_if_q8_level(divu(accum[i],ok));
   }
  }
 }
 if(!km_power_switch_off()){
  api->tune(c->hz,1);
  api->delay_us(90000);
 }
 zero(u->bmp,ROWS*16);zero(u->wf,WFN*16);
 if(best<255){
  u->reference=best;
  u->have_reference=1;
 }
}
static int surf_iq_zoom(const k6_api_t *api,km_surf_zoom_t *c){
 uint32_t room;uint8_t *base=api->scratch(&room);
 if(!base||room<sizeof(k6_if_scan_frame_t)+sizeof(iq_ui_t)+KM_SURF_HOST_RESERVE)return -9;
 k6_if_scan_frame_t *f=(k6_if_scan_frame_t*)(void*)(base+room-sizeof(k6_if_scan_frame_t));
 iq_ui_t *u=(iq_ui_t*)(void*)((uint8_t*)f-sizeof(iq_ui_t));
 zero((uint8_t*)u,sizeof(*u));
 u->view=1;
 if(c->zoom<1||c->zoom>3)c->zoom=1;
 /* A key that entered SURF-IQ must be released before further commands. */
 if(!c->timeout_ms)for(unsigned n=0;n<300&&key(api)&&!km_power_switch_off();n++)api->delay_us(10000);
 api->lcd_text(0,"SURF IQ  CALIBRATING");
 learn_quiet_reference(api,c,f,u);
 uint32_t start=api->ms(), tuned=0,rate=11000;
 int ret=0;
 while(!km_power_switch_off()){
  if(c->timeout_ms && (uint32_t)(api->ms()-start)>=c->timeout_ms)break;
  if(api->cancel_poll()==1)break;
  int k=key(api);
  uint32_t now=api->ms(),delta=0;
  int nav=(k=='U'||k=='D');
  int event=k!=u->held;
  if(nav && event){u->hold_since=now;u->next_rep=now+400u;}
  if(nav && !event && (int32_t)(now-u->next_rep)>=0){
    event=1;
    delta=now-u->hold_since;
    u->next_rep=now+km_surf_nav_period(delta);
  }
  if(k && event){
   if(k=='X'){ret='X';break;}
   if(k=='3'&&c->zoom==1)break;
   if(k=='3'&&c->zoom>1)c->zoom--;
   if(k=='1'&&c->zoom<3)c->zoom++;
   if(k=='2')u->view^=1;
   if(k=='U'){
    uint32_t step=c->step*km_surf_nav_step(delta);
    if(c->hz<=c->hi-step){c->hz+=step;tuned=0;}
   }
   if(k=='D'){
    uint32_t step=c->step*km_surf_nav_step(delta);
    if(c->hz>=c->lo+step){c->hz-=step;tuned=0;}
   }
   if(k=='5'){c->hz=c->home;tuned=0;}
   if(k=='A'||k=='B'||k=='N'){ret=k;break;}
   if(k=='#'||k=='4'||k=='7'||k=='8'||k=='9'||k=='*'||k=='0'||k=='W'){ret=k;break;}
   u->wf_count=0;u->wf_head=0;u->smooth_valid=0;
  }
  u->held=k;
  if(!tuned){api->tune(c->hz,1);api->delay_us(150000);tuned=1;}
  int rc=api->scan_iq(f,sizeof(*f),8);
  if(rc){if(++u->miss>12){ret=-10;break;}continue;}
  rate=f->rate;u->frames++;
  const unsigned spans[]={0,10000,5000,2500};
  unsigned span=spans[c->zoom],bins=divu(span*128u,rate);
  if(bins>128)bins=128;
  if(!bins)bins=1;
  unsigned first=(128-bins)/2, sum=0,min=255;
  int exponent=k6_if_frame_exponent(f);
  for(unsigned i=0;i<NV;i++){
   unsigned idx=first+divu(i*(bins-1),NV-1),v=f->levels[idx];
   if(exponent>=0){
    uint32_t power=k6_if_power_q8(k6_if_bin_power(f->snapshot.fft[(64u-idx)&127u]),(unsigned)exponent);
    u->smooth[i]=u->smooth_valid?k6_if_power_ema(u->smooth[i],power):power;
    v=k6_if_q8_level(u->smooth[i]);
   }
   if(v>63)v=63;
   if(u->have_reference)v=km_surf_equalized_level(v,u->reference_bins[idx]);
   u->lv[i]=(uint8_t)v;sum+=v;if(v<min)min=v;
  }
  /* Fixed quiet-channel reference: a signal filling all bins must remain
     visible, not disappear into a per-frame automatic floor. */
  unsigned floor=u->have_reference?7u:(min+divu(sum,NV))/2;
  u->smooth_valid=exponent>=0;
  add_history(u,floor);
  paint(u,c,span,floor);
  char s[32],*p=s;
  const char*zn=c->zoom==1?"10k":c->zoom==2?"5k":"2.5k";
  *p++='S';*p++='U';*p++='R';*p++='F';*p++=' ';*p++='I';*p++='Q';*p++=' ';
  while(*zn)*p++=*zn++;
  *p++=' ';*p++=u->view?'W':'B';*p=0;
  api->lcd_text(0,s);
  p=decimal(s,divu(c->hz,1000000u));*p++='.';
  uint32_t frac=c->hz-divu(c->hz,1000000u)*1000000u;
  for(unsigned n=0;n<4;n++){unsigned pw=n==0?100000:n==1?10000:n==2?1000:100;unsigned digit=divu(frac,pw);*p++=(char)('0'+digit);frac-=digit*pw;}
  *p++=' ';int d=KM_RSSI_DBM(api->fd_read(0x67));if(d<0){*p++='-';d=-d;}p=decimal(p,(uint32_t)d);*p=0;
  api->lcd_text(1,s);
  api->lcd_text(5,c->zoom==1?"-5k       0       +5k":c->zoom==2?"-2.5k     0     +2.5k":"-1.25k    0    +1.25k");
  api->lcd_wf(u->bmp,ROWS,0);
  api->lcd_flush();
 }
 {char report[48],*p=report;
   *p++='i';*p++='q';*p++=' ';*p++='f';*p++='=';
   p=decimal(p,u->frames);*p++=' ';*p++='l';*p++='=';
   p=decimal(p,u->miss);*p++=' ';*p++='r';*p++='=';
   p=decimal(p,rate);*p++=' ';*p++='z';*p++='=';
   p=decimal(p,c->zoom);*p++=' ';*p++='q';*p++='=';
   p=decimal(p,u->have_reference?u->reference:0);*p=0;api->say(report);
 }
 return ret;
}
int k6_main(const k6_api_t *api){
 if(api->level<34||!api->scan_surf||!api->scan_iq||!api->scan_key)return -34;
 return api->scan_surf((uintptr_t)&surf_iq_zoom,SURF_RUN_FLAGS);
}
