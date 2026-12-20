#include <assert.h>
#include <limits.h>
#include "flux_rx_squelch.h"

int main(void) {
    flux_rx_squelch_t s;
    assert(!flux_rx_squelch_init(0,-100,6));
    assert(!flux_rx_squelch_init(&s,-200,6));
    assert(!flux_rx_squelch_init(&s,-100,0));
    assert(!flux_rx_squelch_init(&s,-100,21));
    assert(flux_rx_squelch_init(&s,-100,6));
    assert(!s.is_open && s.open_dbm==-100 && s.close_dbm==-106);
    assert(flux_rx_squelch_sample(&s,-99)==0);
    assert(flux_rx_squelch_sample(&s,-125)==0); /* one spike rejected */
    assert(flux_rx_squelch_sample(&s,-99)==0);
    assert(flux_rx_squelch_sample(&s,-95)==1);
    assert(s.is_open);
    assert(flux_rx_squelch_sample(&s,-105)==0); /* hysteresis holds */
    assert(flux_rx_squelch_sample(&s,-110)==0);
    assert(flux_rx_squelch_sample(&s,-105)==0); /* closed count resets */
    assert(flux_rx_squelch_sample(&s,-110)==0);
    assert(flux_rx_squelch_sample(&s,-120)==0);
    assert(flux_rx_squelch_sample(&s,-107)==-1);
    assert(!s.is_open);
    assert(flux_rx_squelch_sample(&s,-90)==0);
    assert(flux_rx_squelch_sample(&s,-90)==1);
    assert(flux_rx_squelch_sample(&s,INT_MAX)==-1); /* fail closed */
    assert(flux_rx_squelch_sample(&s,INT_MIN)==0);
    assert(flux_rx_squelch_init(&s,-110,6));
    assert(flux_rx_squelch_sample(&s,-109)==0);
    flux_rx_squelch_reset(&s);
    assert(!s.is_open && !s.above && !s.below);
    assert(flux_rx_squelch_sample(&s,-109)==0);
    assert(!s.is_open);
    return 0;
}
