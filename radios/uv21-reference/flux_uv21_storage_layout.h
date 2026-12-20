/* Proposed UV-21 V0.06 KUL2 partition, OFFLINE only until physical
 * NOR boundaries and write/erase adapters are independently qualified.
 * Preserve factory data and the upstream 0x1f0000 codebook reservation. */
#ifndef FLUX_UV21_STORAGE_LAYOUT_H
#define FLUX_UV21_STORAGE_LAYOUT_H
#define FLUX_UV21_NOR_BYTES 0x200000u
#define FLUX_UV21_USER_BASE 0x160000u
#define FLUX_UV21_USER_END  0x1e0000u
#define FLUX_UV21_STORE_BYTES (FLUX_UV21_USER_END-FLUX_UV21_USER_BASE)
#define FLUX_UV21_STORE_PHYSICAL_WRITE_ALLOWED 0
/* A subtraction-based bound check, safe even for adversarial uint32 values.
 * This is a partition predicate, NOT permission to issue a NOR command. */
#include <stdint.h>
static inline int flux_uv21_store_contains(uint32_t addr,uint32_t n){
    return n && addr>=FLUX_UV21_USER_BASE && addr<FLUX_UV21_USER_END
        && n<=FLUX_UV21_USER_END-addr;
}
#endif
