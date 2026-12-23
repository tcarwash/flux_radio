/* One-shot guarded native low-power carrier reference, dummy-load bench only.
 * No RFIC writes, no alternate PA settings, no production registration. */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
int k6_main(const k6_api_t *a){
 if(!a||a->abi!=1||a->level<3||a->rx_hz()!=446000000u||a->fd_read(0)!=0x4829u||a->key_down()||km_power_switch_off()||(a->fd_read(0x30)&2u)||KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -1;
 if(a->tx_on(650u)!=0)return -2;
 int rc=72;
 for(unsigned i=0;i<100u;i++){
  if(a->key_down()||km_power_switch_off()||!(a->fd_read(0x30)&2u)){rc=-3;break;}
  a->delay_us(2000u);
 }
 a->tx_off();return rc;
}
