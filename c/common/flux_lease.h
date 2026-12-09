/* Cooperative, all-or-nothing resource ownership. SPDX-License-Identifier: MIT */
#ifndef FLUX_LEASE_H
#define FLUX_LEASE_H
#include <stdint.h>

#define FLUX_RES_RF      (1u<<0)
#define FLUX_RES_AUDIO   (1u<<1)
#define FLUX_RES_DISPLAY (1u<<2)
#define FLUX_RES_BUS     (1u<<3)
#define FLUX_RES_ALL     15u

/* Zero-initialize once at service startup. Serialized caller only; no IRQ,
 * forced revocation, waiting, recursion or automatic priority inheritance.
 * Hardware access is safe only if every relevant client honors these leases. */
typedef struct {
    uint32_t generation, held[4];
} flux_arbiter_t;
typedef struct { uint32_t id; uint8_t mask; } flux_lease_t;

/* All requested resources are acquired atomically, or none. A fresh/empty
 * output ticket is required. Exhaustion fails closed rather than recycling IDs.
 * The ticket identifies a cooperative owner, not a security credential. */
static inline int flux_lease_acquire(flux_arbiter_t *a,uint8_t mask,flux_lease_t *out) {
    if(!a || !out || out->id || out->mask || !mask ||
       (mask & ~FLUX_RES_ALL) || a->generation==UINT32_MAX) return 0;
    for(unsigned i=0;i<4;++i)
        if((mask&(1u<<i)) && a->held[i]) return 0;
    uint32_t id=++a->generation;
    for(unsigned i=0;i<4;++i) if(mask&(1u<<i)) a->held[i]=id;
    out->id=id;out->mask=mask;
    return 1;
}
static inline int flux_lease_valid(const flux_arbiter_t *a,const flux_lease_t *t) {
    if(!a || !t || !t->id || !t->mask || (t->mask & ~FLUX_RES_ALL)) return 0;
    /* Exact mask required: no partial releases or forged subset tickets. */
    for(unsigned i=0;i<4;++i)
        if((a->held[i]==t->id) != !!(t->mask&(1u<<i))) return 0;
    return 1;
}
static inline int flux_lease_release(flux_arbiter_t *a,flux_lease_t *t) {
    if(!flux_lease_valid(a,t)) return 0;
    for(unsigned i=0;i<4;++i) if(t->mask&(1u<<i)) a->held[i]=0;
    t->id=0;t->mask=0;
    return 1;
}
#endif
