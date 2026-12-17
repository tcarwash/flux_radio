/* Dedicated isolated exciter-lab diagnostic, never production registration.
 * Dummy load, one bounded TX lease. PACTL remains off for all gain steps. */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
static int valid(const k6_api_t *a){
 return !a->key_down()&&!km_power_switch_off()&&a->fd_read(0x30)==0xc1fa;
}
static int hold(const k6_api_t *a,unsigned ms){
 while(ms--){if(!valid(a))return -1;a->delay_us(1000);}
 return valid(a)?0:-1;
}
int k6_main(const k6_api_t *a){
 int result=-3;unsigned i;
 static const uint16_t codes[]={0x22,0x1a,0x12,0x0a,0x02,0x0a,0x12,0x1a,0x22};
 if(!a||a->abi!=1||a->level<3||a->rx_hz()!=446000000u||a->fd_read(0)!=0x4829||
    a->key_down()||km_power_switch_off()||(a->fd_read(0x30)&2u)||
    KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -1;
 if(a->tx_on(650u))return -2;
 if(a->fd_read(0x19)!=0x1041u||a->fd_read(0x36)!=0xb4a2u)goto done;
 if(hold(a,30)||a->tx_pa(0)||a->fd_read(0x36)!=0x22u||hold(a,25))goto done;
 for(i=0;i<sizeof codes/sizeof codes[0];i++){
  if(!valid(a)||a->fd_write(0x36,codes[i])||a->fd_read(0x36)!=codes[i]||hold(a,30))goto done;
 }
 result=78;
done:
 (void)a->tx_pa(0);a->tx_off();
 a->say(result==78?"exciter ladder: 22,1a,12,0a,02,0a,12,1a,22":"exciter ladder refused/aborted");
 return result;
}
