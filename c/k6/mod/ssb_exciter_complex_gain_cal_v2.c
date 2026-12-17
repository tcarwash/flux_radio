/*
 * LAB-ONLY PA-OFF complex-gain calibration, no FSK or phase writes.
 * User dummy load + RTL-SDR and isolated opt-in fast host required.
 * REG36 values all previously measured and on the reviewed whitelist.
 * 150ms PA-off SDR settling, then 18 x10ms plateaus and 3 groups of 12 alternating 2ms steps.
 * One guarded 650ms TX lease; no PA-on during register modulation.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#define HZ 446000000u
#define LEASE 650u
static int safe(const k6_api_t *a) {
 return (a->fd_read(0x30)==0xc1fau)&&!a->key_down()&&!km_power_switch_off();
}
static int dwell(const k6_api_t *a,unsigned usec) {
 while(usec) {
  unsigned chunk=usec>1000u?1000u:usec;
  if(!safe(a))return -1;
  a->delay_us(chunk);
  usec-=chunk;
 }
 return safe(a)?0:-1;
}
int k6_main(const k6_api_t *a){
 int result=-3;unsigned j,k;
 static const uint16_t plateau[6]={0x22,0x1a,0x22,0x12,0x22,0x0a};
 static const uint16_t lows[3]={0x1a,0x12,0x0a};
 if(!a||a->abi!=1||a->level<3||a->rx_hz()!=HZ||
    a->fd_read(0)!=0x4829||
    a->key_down()||km_power_switch_off()||
    (a->fd_read(0x30)&2u)||
    KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -1;
 a->delay_us(30000);
 if(a->key_down()||km_power_switch_off()||(a->fd_read(0x30)&2u)||
    KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -2;
 if(a->tx_on(LEASE))return -3;
 if(a->fd_read(0x19)!=0x1041u||
    a->fd_read(0x36)!=0xb4a2u)goto done;
 if(dwell(a,40000u)||a->tx_pa(0)||
    a->fd_read(0x36)!=0x22u||dwell(a,150000u))goto done;
 /* Full physical REG36 preflight and shadow arming before any fast writes. */
 if(a->fd_write(0x36,0x22u)||a->fd_read(0x36)!=0x22u)goto done;
 /* Repeated reference immediately before and after each lower code. */
 for(k=0;k<3u;k++){
  for(j=0;j<6u;j++){
   uint16_t code=plateau[j];
   if(!safe(a)||a->fd_write(0x36,code)||dwell(a,10000u))goto done;
  }
 }
 /* Transient steps: 12 half-cycles at 2ms, per allowed gain pair. */
 for(k=0;k<3u;k++){
  for(j=0;j<12u;j++){
   uint16_t code=(j&1u)?0x22u:lows[k];
   if(!safe(a)||a->fd_write(0x36,code)||dwell(a,2000u))goto done;
  }
 }
 /* Last command returns to the reference; allow deterministic settle. */
 if(!safe(a)||a->fd_write(0x36,0x22u)||dwell(a,10000u))goto done;
 result=88;
done:
 (void)a->tx_pa(0);
 a->tx_off();
 a->say(result==88?"PA-off G36 complex gain v2 18+36":"PA-off G36 calibration aborted");
 return result;
}
