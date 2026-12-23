/* PA-off gain characterization, bounded isolated K6B live-slot-30 exciter lab.
 * Interleave calibrated 0x22 reference levels between each low gain.
 * Dummy load required. No direct PA/APC writes and no burst retries. */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"

static int valid(const k6_api_t *a) {
 return !a->key_down() && !km_power_switch_off() && a->fd_read(0x30)==0xc1fa;
}
static int hold(const k6_api_t *a,unsigned ms) {
 while(ms--) {
  if(!valid(a))return -1;
  a->delay_us(1000);
 }
 return valid(a)?0:-1;
}
int k6_main(const k6_api_t *a) {
 static const uint16_t seq[]={
  0x22,0x1a,0x22,0x12,0x22,0x0a,0x22,0x02,0x22,
  0x02,0x22,0x0a,0x22,0x12,0x22,0x1a,0x22
 };
 int result=-3;unsigned i;
 if(!a||a->abi!=1||a->level<3||a->rx_hz()!=446000000u||a->fd_read(0)!=0x4829||
    a->key_down()||km_power_switch_off()||(a->fd_read(0x30)&2u)||
    KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -1;
 if(a->tx_on(650u))return -2;
 if(a->fd_read(0x19)!=0x1041u||a->fd_read(0x36)!=0xb4a2u)goto done;
 if(hold(a,20)||a->tx_pa(0)||a->fd_read(0x36)!=0x22u||hold(a,35))goto done;
 for(i=0;i<sizeof(seq)/sizeof(seq[0]);i++) {
  if(!valid(a)||a->fd_write(0x36,seq[i])||a->fd_read(0x36)!=seq[i]||hold(a,18))goto done;
 }
 result=79;
done:
 (void)a->tx_pa(0);
 a->tx_off();
 a->say(result==79?"ssb exciter interleaved 17x18ms done":"ssb exciter interleaved aborted");
 return result;
}
