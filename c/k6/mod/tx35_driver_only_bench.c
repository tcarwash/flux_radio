/* FD6818B TX35: one bounded driver-only PA-off qualitative RF test.
 * External PACTL output stays off during all driver-code transitions.
 * Existing radio TX lease/TIM14 watchdog and stock TX-off retained.
 */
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
    int result=-1;
    unsigned i;
    uint16_t pa;
    if(!a || a->abi!=1 || a->level<3 || a->rx_hz()!=446000000u ||
       a->fd_read(0)!=0x4829 || (a->fd_read(0x30)&2u) ||
       a->fd_read(0x19)!=0x1041 || a->key_down() || km_power_switch_off())
       return -1;
    if(a->tx_on(650)!=0)return -2;
    if(a->tx_pa(0)!=0 || a->fd_read(0x36)!=0x0022 || hold(a,25)) {
        result=-3;goto done;
    }
    /* Strong reference carrier to locate the frequency precisely. */
    if(a->tx_pa(1)!=0) {result=-4;goto done;}
    pa=a->fd_read(0x36);
    if((pa&0x00ffu)!=0x00a2u || (pa>>8)<32u) {result=-5;goto done;}
    if(hold(a,60)) {result=-6;goto done;}
    if(a->tx_pa(0)!=0 || a->fd_read(0x36)!=0x0022) {result=-7;goto done;}
    if(hold(a,45)) {result=-8;goto done;}
    /* 4 x 30/30 ms: external PA/PACTL remain OFF throughout. */
    for(i=0;i<4;i++) {
        if(a->fd_write(0x36,0x001au)!=0 ||
           a->fd_read(0x36)!=0x001au) {result=-9;goto done;}
        if(hold(a,30)) {result=-10;goto done;}
        if(a->fd_write(0x36,0x0022u)!=0 ||
           a->fd_read(0x36)!=0x0022u) {result=-11;goto done;}
        if(hold(a,30)) {result=-12;goto done;}
    }
    if(hold(a,30)) {result=-13;goto done;}
    result=44;
done:
    /* REG36 PA OFF is reasserted even on a failed module write. */
    (void)a->tx_pa(0);
    a->tx_off();
    a->say(result==44?"driver only 4x30ms complete":"driver only aborted");
    return result;
}
