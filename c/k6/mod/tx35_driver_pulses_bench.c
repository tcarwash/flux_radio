/* Physical bench-only: one bounded driver-gain pulse train at 446 MHz.
 * Preserve the calibrated REG36 upper APC byte and restore the exact
 * original driver byte after each down-step. No bias changes.
 * The host has the existing independent TX watchdog and 650-ms TX lease.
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
static int pair(const k6_api_t *a,uint16_t original,uint16_t down,unsigned duration) {
    if(a->fd_write(0x36,down)!=0 || a->fd_read(0x36)!=down) return -1;
    if(hold(a,duration)) return -2;
    if(a->fd_write(0x36,original)!=0 || a->fd_read(0x36)!=original) return -3;
    if(hold(a,duration)) return -4;
    return 0;
}
int k6_main(const k6_api_t *a) {
    uint16_t orig=0,down=0;
    unsigned i;
    int result=-1,started=0;
    if(!a || a->abi!=1 || a->level<3 || a->rx_hz()!=446000000u ||
       a->fd_read(0)!=0x4829 || (a->fd_read(0x30)&2) ||
       a->fd_read(0x19)!=0x1041 || a->key_down() || km_power_switch_off())return -1;
    if(a->tx_on(650)!=0) return -2;
    started=1;
    if(a->tx_pa(0)!=0 || a->fd_read(0x36)!=0x0022 || hold(a,20)) {result=-3;goto done;}
    if(a->tx_pa(1)!=0) {result=-4;goto done;}
    orig=a->fd_read(0x36);
    if((orig&255u)!=0xa2 || (orig>>8)<32) {result=-5;goto done;}
    down=(orig&0xff00u)|0x9au;
    if(hold(a,50)) {result=-6;goto done;}
    for(i=0;i<8;i++) if(pair(a,orig,down,5)) {result=-7;goto done;}
    for(i=0;i<12;i++) if(pair(a,orig,down,2)) {result=-8;goto done;}
    for(i=0;i<16;i++) if(pair(a,orig,down,1)) {result=-9;goto done;}
    if(hold(a,45)) {result=-10;goto done;}
    result=36;
done:
    if(started){
        /* Last active test step already restored; PA off before RX. */
        (void)a->tx_pa(0);
        a->tx_off();
    }
    a->say(result==36?"driver pulses 5/2/1 ms done":"driver pulses aborted");
    return result;
}
