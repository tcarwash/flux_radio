/* Read-only SSB preflight, no register writes or TX calls. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"
static const uint8_t regs[]={0x00,0x07,0x08,0x19,0x30,0x36,0x37,0x40,0x51,0x52,0x70,0x71,0x72};
static char *hex(char *p,unsigned n,unsigned digits){while(digits){--digits;*p++="0123456789ABCDEF"[(n>>(4u*digits))&15u];}return p;}
int k6_main(const k6_api_t *a){
 if(!a||a->abi!=1u||a->level<2u||a->key_down()||km_power_switch_off()||(a->fd_read(0x30)&2u))return -1;
 if(a->fd_read(0)!=0x4829u)return -2;
 for(unsigned i=0;i<sizeof regs;i++){
   if(a->key_down()||km_power_switch_off()||(a->fd_read(0x30)&2u))return -3;
   unsigned v=a->fd_read(regs[i]);char line[12],*p=line;*p++='R';p=hex(p,regs[i],2);*p++='=';p=hex(p,v,4);*p=0;a->say(line);
 }
 return (a->fd_read(0x30)&2u)?-4:42;
}
