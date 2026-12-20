/* Shared receive-only VFO state. No board drivers, TX, heap or persistence.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_VFO_H
#define FLUX_VFO_H
#include <stdint.h>
#include "flux_input.h"

enum {
    FLUX_VFO_NONE=0, FLUX_VFO_REDRAW=1, FLUX_VFO_RETUNE=2,
    FLUX_VFO_REJECTED=4, FLUX_VFO_EDITING=8, FLUX_VFO_MENU=16
};

typedef struct {
    uint32_t lo, hi; /* inclusive receive-only Hz limits */
} flux_vfo_range_t;

typedef struct {
    uint32_t hz[2];
    uint8_t active;
    uint8_t step_index; /* 5, 10, 25 kHz */
    uint8_t tuning;     /* when true UP/DOWN adjust selected VFO */
    uint8_t edit_len;   /* 0: no edit; otherwise [1..6] digit count */
    char edit[7];
} flux_vfo_t;

void flux_vfo_init(flux_vfo_t *v, uint32_t primary_hz, uint32_t secondary_hz);
int flux_vfo_valid(uint32_t hz, const flux_vfo_range_t *ranges, unsigned count);
uint32_t flux_vfo_current(const flux_vfo_t *v);
uint32_t flux_vfo_step_hz(const flux_vfo_t *v);

/* A SURF/module handoff is authoritative for the currently selected VFO. */
int flux_vfo_adopt(flux_vfo_t *v, uint32_t hz,
                   const flux_vfo_range_t *ranges, unsigned count);

/* Call for PRESS / REPEAT with key mapped through flux_input.h.
 * In direct-entry mode six keypad digits plus MENU commit atomically;
 * EXIT cancels; '#' removes a digit. Rejected edits never retune.
 * MENU outside edit belongs to the enclosing application menu. */
unsigned flux_vfo_key(flux_vfo_t *v, flux_key_event_t e,
                      const flux_vfo_range_t *ranges, unsigned count);
#endif
