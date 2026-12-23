/* FD6818B: one relative internal-driver gain step; no APC/bias changes. */
#define K6_MODULE_LEVEL 3
#include "../k6_mod.h"
static int hold(const k6_api_t *a,unsigned ms) {
    while(ms--) {
        if(a->key_down() || km_power_switch_off()) return -1;
        a->delay_us(1000);
    }
    return 0;
}
int k6_main(const k6_api_t *a) {
    uint16_t orig,down;
    int result=-1;
    if(a->abi!=1 || a->level<3 || a->rx_hz()!=446000000u ||
       a->fd_read(0)!=0x4829 || (a->fd_read(0x30)&2) ||
       a->fd_read(0x19)!=0x1041 || a->key_down() || km_power_switch_off())return -1;
    if(a->tx_on(650)!=0)return -2;
    if(a->tx_pa(0)!=0 || a->fd_read(0x36)!=0x0022 || hold(a,20)) {result=-3;goto stop;}
    if(a->tx_pa(1)!=0) {result=-4;goto stop;}
    orig=a->fd_read(0x36);
    if((orig&255)!=0xa2 || orig>>8<32) {result=-5;goto stop;}
    down=(orig&0xff00)|0x9a;
    if(hold(a,75)) {result=-6;goto stop;}
    if(a->fd_write(0x36,down)!=0 || a->fd_read(0x36)!=down) {result=-7;goto stop;}
    if(hold(a,75)) {result=-8;goto stop;}
    if(a->fd_write(0x36,orig)!=0 || a->fd_read(0x36)!=orig) {result=-9;goto stop;}
    if(hold(a,75)) {result=-10;goto stop;}
    result=63;
stop:
    (void)a->tx_pa(0);
    a->tx_off();
    a->say(result==63?"driver step completed":"driver step aborted");
    return result;
}
