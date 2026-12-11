/* Research-only five-page installer core; requires explicit research profile.
 * Caller must hold exclusive flash/arena ownership; no RF or execution. */
#ifndef FLUX_SYSTEM_PROVISION_RESEARCH_H
#define FLUX_SYSTEM_PROVISION_RESEARCH_H
#include "system_page.h"
typedef struct {
    uint32_t next_address;
    uint32_t erased_until;
    uint32_t arena;
    uint8_t build[8];
    uint8_t next_index;
    uint8_t active;
} ks_provision_t;
int ks_provision_begin(ks_provision_t *, const kl_flash_t *, uint32_t arena, const uint8_t build[8]);
int ks_provision_page(ks_provision_t *, const kl_flash_t *, const uint8_t *page,
                      unsigned size);
int ks_provision_finish(ks_provision_t *, const kl_flash_t *);
#endif
