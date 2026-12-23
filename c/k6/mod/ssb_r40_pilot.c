/* One-shot PA-off REG40 pilot, dummy-load bench only. Host must verify exact
 * build, chip, postflight and SDR readiness before execution. No production registration.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
#define HZ 446000000u
static int hold(const k6_api_t *a,unsigned us){while(us){if(a->key_down()||km_power_switch_off()||!(a->fd_read(0x30)&2u))return -1;unsigned n=us>2000?2000:us;a->delay_us(n);us-=n;}return 0;}
static int wr(const k6_api_t *a,uint8_t r,uint16_t v){return a->fd_write(r,v)||a->fd_read(r)!=v;}
int k6_main(const k6_api_t *a){
 if(!a||a->abi!=1||a->level<3||a->rx_hz()!=HZ||a->fd_read(0)!=0x4829||a->key_down()||km_power_switch_off()||(a->fd_read(0x30)&2u)||a->fd_read(0x08)!=0)return -1;
 if(KM_RSSI_DBM(a->fd_read(0x67))>=-90)return -2;
 if(a->tx_on(650u)!=0)return -3;
 int rc=-4,changed=0;uint16_t r40=0,r51=0,r07=0;
 if(a->tx_pa(0)!=0)goto stop;
 if(a->fd_read(0x36)!=0x0022||!(a->fd_read(0x30)&2u)||a->fd_read(0x08)!=0)goto stop;
 r40=a->fd_read(0x40);r51=a->fd_read(0x51);r07=a->fd_read(0x07);
 if((r40&0xff00)!=0x3500||(r40&255u)<2u||(r40&255u)>32u)goto stop;
 a->say("r40 base PA off");if(hold(a,40000))goto stop;
 changed=1;
 if(wr(a,0x51,0)||wr(a,0x07,0x0ad7)||a->fd_write(0x08,0x0fff)||a->fd_write(0x08,0x87ff)||wr(a,0x51,0xa020))goto stop;
 a->say("r40 prime");if(hold(a,60000))goto stop;
 if(wr(a,0x40,(uint16_t)(r40-1u)))goto stop;
 a->say("r40 down one");if(hold(a,60000))goto stop;
 if(wr(a,0x40,r40))goto stop;
 a->say("r40 restore");if(hold(a,60000))goto stop;
 rc=40;
stop:
 (void)a->tx_pa(0);
 if(changed){int bad=0;bad|=wr(a,0x51,0);bad|=wr(a,0x40,r40);bad|=a->fd_write(0x08,0);bad|=a->fd_write(0x08,0x8000);bad|=wr(a,0x07,r07);bad|=wr(a,0x51,r51);if(bad)rc=-5;}
 a->tx_off();return rc;
}
