/* ONE short 0x11 pulse (22ms), between measured 0x12 references.
 * This tests 0x11 against previously calibrated 0x12, with 0x22 arming ONLY.
 * If it increases RF amplitude, stop and prohibit further codes.
 * Requires special strict slow VREG lab policy, one dummy-load TX.
 */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#define HZ 446000000u
static int safe(const k6_api_t *a){
 return a->fd_read(0x30)==0xc1fau&&a->fd_read(0x19)==0x1041u&&
        !a->key_down()&&!km_power_switch_off();
}
static int dwell(const k6_api_t *a,unsigned usec){
 while(usec){
  unsigned n=usec>1500u?1500u:usec;
  if(!safe(a))return -1;
  a->delay_us(n);usec-=n;
 }
 return safe(a)?0:-1;
}
int k6_main(const k6_api_t *a){
 int result=-3;unsigned i;
 static const uint16_t code[]={0x22,0x12,0x11,0x12,0x22};
 if(!a||a->abi!=1||a->level<3||a->rx_hz()!=HZ||a->fd_read(0)!=0x4829||
    a->key_down()||km_power_switch_off()||(a->fd_read(0x30)&2u)||
    KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -1;
 a->delay_us(30000);
 if(a->key_down()||km_power_switch_off()||(a->fd_read(0x30)&2u)||
    KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -2;
 if(a->tx_on(650u))return -3;
 if(a->fd_read(0x19)!=0x1041u||a->fd_read(0x36)!=0xb4a2u)goto done;
 if(dwell(a,40000u)||a->tx_pa(0)!=0||a->fd_read(0x36)!=0x22u)goto done;
 /* Let the SDR gain change propagate to its buffered IQ before modulating. */
 if(dwell(a,145000u))goto done;
 for(i=0;i<sizeof(code)/sizeof(code[0]);i++){
  if(!safe(a)||a->fd_write(0x36,code[i])||
      a->fd_read(0x36)!=code[i]||dwell(a,22000u))goto done;
 }
 if(!safe(a)||a->fd_write(0x36,0x22u)||a->fd_read(0x36)!=0x22u||
    dwell(a,10000u))goto done;
 result=90;
done:
 (void)a->tx_pa(0);
 a->tx_off();
 a->say(result==90?"G36 secondary field 12-11 test":"G36 secondary field aborted");
 return result;
}
