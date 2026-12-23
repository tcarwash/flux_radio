#include <assert.h>
#include "flux_rx_health.h"
int main(void) {
    const uint8_t t[6]={125,132,138,146,160,185};
    const uint8_t blank[6]={130,139,156,165,183,0};
    assert(flux_rx_battery_valid(0,t,6));
    assert(flux_rx_battery_bars(165u<<4,t,6)==3);
    assert(flux_rx_battery_bars(186u<<4,t,6)==4);
    assert(flux_rx_battery_bars(185u<<4,t,6)==3);
    assert(flux_rx_battery_bars(132u<<4,t,6)==0);
    assert(flux_rx_battery_bars(138u<<4,t,6)==0);
    assert(flux_rx_battery_bars(139u<<4,t,6)==1);
    assert(flux_rx_battery_bars(147u<<4,t,6)==2);
    assert(!flux_rx_battery_valid(3000,blank,6));
    assert(!flux_rx_battery_valid(4096,t,6));
    assert(!flux_rx_battery_valid(100,0,6));
    assert(flux_rx_battery_bars(4096,t,6)==0);
    return 0;
}
