/* Bounded, allocation-free RX-acquisition evidence statistics.
 * This is NOT a sample decoder or a proof of audio provenance. Raw
 * channels can be VOX envelopes, telemetry or chipset status words.
 * Written as portable C so future radio backends can report comparable
 * diagnostic observations without pretending to offer timed PCM.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_ACQUISITION_EVIDENCE_H
#define FLUX_ACQUISITION_EVIDENCE_H
#include <stdint.h>
typedef struct {
    uint32_t sum;
    uint16_t min, max, previous;
    uint16_t changes;
    uint16_t count;
} flux_evidence_t;
static inline void flux_evidence_reset(flux_evidence_t *s) {
    if (!s) return;
    s->sum=0; s->min=0xffffu; s->max=0u;
    s->previous=0; s->changes=0; s->count=0;
}
/* Diagnostic only: at most 64 uncalibrated 16-bit observations. */
static inline int flux_evidence_add(flux_evidence_t *s,uint16_t value) {
    if(!s || s->count>=64u)return 0;
    if(s->count && value!=s->previous)s->changes++;
    if(value<s->min)s->min=value;
    if(value>s->max)s->max=value;
    s->sum+=value;s->previous=value;s->count++;
    return 1;
}
static inline int flux_evidence_valid(const flux_evidence_t *s) {
    return s && s->count>0 && s->count<=64 && s->min<=s->max &&
           s->changes<s->count;
}
/* No correlation, frequency response or physical source claim. */
#endif
