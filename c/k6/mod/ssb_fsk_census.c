/* RX-only FSK register census and bus read timing. Never touches FIFO/IRQ
 * clear ports, writes registers, or keys TX. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"
static const uint8_t regs[]={0x00,0x30,0x36,0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x5e,0x70,0x71,0x72};
static char *hx(char *p,unsigned n,unsigned digits){while(digits){--digits;*p++="0123456789ABCDEF"[(n>>(4u*digits))&15u];}return p;}
static int idle(const k6_api_t *a){return !a->key_down()&&!km_power_switch_off()&&!(a->fd_read(0x30)&2u);}
int k6_main(const k6_api_t *a){
 if(!a||a->abi!=1||a->level<2||!idle(a)||a->fd_read(0)!=0x4829)return -1;
 for(unsigned i=0;i<sizeof regs;i++){
  if(!idle(a))return -2;
  char line[12],*p=line;*p++='R';p=hx(p,regs[i],2);*p++='=';p=hx(p,a->fd_read(regs[i]),4);*p=0;a->say(line);
 }
 uint32_t begin=a->ms(); unsigned mix=0;
 for(unsigned i=0;i<256u;i++){
  if((i&15u)==0u&&!idle(a))return -3;
  mix^=a->fd_read(0x70);
  if(a->ms()-begin>500u)return -4;
 }
 uint32_t elapsed=a->ms()-begin;char line[30],*p=line;
 const char tag[]="256 reads ms=0x";for(unsigned i=0;i<sizeof tag-1;i++)*p++=tag[i];p=hx(p,elapsed,4);*p++=' ';p=hx(p,mix,4);*p=0;a->say(line);
 return idle(a)?70:-5;
}
