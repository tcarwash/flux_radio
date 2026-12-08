/* Portable single-key debounce and repeat policy. SPDX-License-Identifier: MIT */
#ifndef FLUX_INPUT_H
#define FLUX_INPUT_H
#include <stdint.h>

/* Logical IDs, independent of GPIO or physical legends; 0 = no key.
 * A/B are side keys, W is VFO A/B, V is VFO/memory. PTT is a separate service. */
enum {
    FLUX_KEY_NONE = 0, FLUX_KEY_MENU = 'M', FLUX_KEY_EXIT = 'X',
    FLUX_KEY_UP = 'U', FLUX_KEY_DOWN = 'D', FLUX_KEY_SIDE1 = 'A',
    FLUX_KEY_SIDE2 = 'B', FLUX_KEY_BAND = 'N', FLUX_KEY_VM = 'V',
    FLUX_KEY_AB = 'W'
};
enum { FLUX_KEY_IDLE, FLUX_KEY_PRESS, FLUX_KEY_RELEASE, FLUX_KEY_REPEAT };
typedef struct { uint8_t kind, key; } flux_key_event_t;

/* Two consecutive equal samples at least 10 ms apart (caller checks due).
 * A key replacement reports a new press; clients needing a full release stream
 * must synthesize the previous release on replacement. Legacy K6 modules
 * consume only press/repeat. No catch-up burst after a slow poll. */
static inline int flux_key_due(uint32_t now, uint32_t last) {
    return now - last >= 10u;
}
static inline __attribute__((always_inline))
flux_key_event_t flux_key_sample(uint8_t *raw, uint8_t *held, uint32_t *repeat_at,
                                uint8_t sample, uint32_t now,
                                uint32_t first_ms, uint32_t repeat_ms) {
    if (sample != *raw) {
        *raw = sample;
        return (flux_key_event_t){FLUX_KEY_IDLE,0};
    }
    if (sample != *held) {
        uint8_t old = *held;
        *held = sample;
        *repeat_at = now + first_ms;
        return sample ? (flux_key_event_t){FLUX_KEY_PRESS,sample} :
                        (flux_key_event_t){FLUX_KEY_RELEASE,old};
    }
    if ((sample == FLUX_KEY_UP || sample == FLUX_KEY_DOWN) &&
        (int32_t)(now - *repeat_at) >= 0) {
        *repeat_at = now + repeat_ms;
        return (flux_key_event_t){FLUX_KEY_REPEAT,sample};
    }
    return (flux_key_event_t){FLUX_KEY_IDLE,0};
}
#endif
