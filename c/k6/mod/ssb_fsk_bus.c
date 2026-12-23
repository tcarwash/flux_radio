/* RX-idle no-op REG70 write timing. Refuse active FSK/tone/TX state. No FIFO,
 * oscillator enable, PA or TX calls. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"
static int idle(const k6_api_t *a){return !a->key_down()&&!km_power_switch_off()&&!(a->fd_read(0x30)&2u)&&a->fd_read(0x58)==0&&a->fd_read(0x59)==0&&a->fd_read(0x70)==0;}
static void report(const k6_api_t *a,uint32_t elapsed){char line[]="256 no-op writes ms=0x0000";for(unsigned i=0;i<4;i++)line[22+i]="0123456789ABCDEF"[(elapsed>>(12-4*i))&15u];a->say(line);}
int k6_main(const k6_api_t *a){
 if(!a||a->abi!=1||a->level<2||a->fd_read(0)!=0x4829||!idle(a))return -1;
 uint32_t begin=a->ms();
 for(unsigned i=0;i<256;i++){
  if((i&15u)==0&&!idle(a))return -2;
  if(a->fd_write(0x70,0)!=0)return -3;
  if(a->ms()-begin>500u)return -4;
 }
 uint32_t elapsed=a->ms()-begin;
 if(!idle(a))return -5;
 report(a,elapsed);return 71;
}
