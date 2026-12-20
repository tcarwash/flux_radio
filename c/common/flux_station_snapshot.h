/* Portable receive station snapshot, not a native settings dump. MIT */
#ifndef FLUX_STATION_SNAPSHOT_H
#define FLUX_STATION_SNAPSHOT_H
#include "flux_vfo.h"
#define FLUX_STATION_BYTES 24u
#define FLUX_STATION_LIGHT_UNSET 65535u
typedef struct {
    uint32_t hz[2],step_hz;
    uint16_t light_seconds;
    uint8_t active;
} flux_station_snapshot_t;
/* Explicit target backlight domain; unset means preserve current setting.
 * Frequencies and step are canonical Hz, not native enum discriminants.
 * No TX, calibration, custom palettes or transient editing state. */
int flux_station_decode(flux_station_snapshot_t *out,const uint8_t *data,
    unsigned n,const flux_vfo_range_t *ranges,unsigned nranges,
    const uint16_t *lights,unsigned nlights);
int flux_station_encode(uint8_t *out,unsigned n,const flux_station_snapshot_t *s,
    const flux_vfo_range_t *ranges,unsigned nranges,const uint16_t *lights,unsigned nlights);
/* Apply validated shared RX VFO state atomically; caller owns retune and
 * any backlight application. Cancel transient editing, preserve no TX state. */
int flux_station_apply_vfo(flux_vfo_t *v,const flux_station_snapshot_t *s,
    const flux_vfo_range_t *ranges,unsigned nranges);
#endif
