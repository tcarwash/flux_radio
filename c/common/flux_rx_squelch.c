#include "flux_rx_squelch.h"

int flux_rx_squelch_init(flux_rx_squelch_t *s, int open_dbm,
                         unsigned hysteresis_db) {
    if (!s || open_dbm < -150 || open_dbm > -40 ||
        hysteresis_db < 2u || hysteresis_db > 20u ||
        open_dbm - (int)hysteresis_db < -170)
        return 0;
    s->open_dbm=(int16_t)open_dbm;
    s->close_dbm=(int16_t)(open_dbm-(int)hysteresis_db);
    flux_rx_squelch_reset(s);
    return 1;
}
void flux_rx_squelch_reset(flux_rx_squelch_t *s) {
    if (!s) return;
    s->is_open=0;
    s->above=0;
    s->below=0;
}
int flux_rx_squelch_sample(flux_rx_squelch_t *s, int dbm) {
    if (!s) return 0;
    /* A corrupted/invalid RSSI report fails closed even if RX was open. */
    if (dbm < -174 || dbm > 81) {
        const int was_open=s->is_open;
        flux_rx_squelch_reset(s);
        return was_open ? -1 : 0;
    }
    if (!s->is_open) {
        if (dbm >= s->open_dbm) {
            if (s->above < 2u) ++s->above;
        } else {
            s->above=0;
        }
        if (s->above>=2u) {
            s->is_open=1;
            s->above=0;
            s->below=0;
            return 1;
        }
    } else {
        if (dbm <= s->close_dbm) {
            if (s->below < 3u) ++s->below;
        } else {
            s->below=0;
        }
        if (s->below>=3u) {
            flux_rx_squelch_reset(s);
            return -1;
        }
    }
    return 0;
}
