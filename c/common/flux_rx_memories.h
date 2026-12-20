/* Bounded RX-only memory view, independent of factory channel banks. MIT */
#ifndef FLUX_RX_MEMORIES_H
#define FLUX_RX_MEMORIES_H
#include "flux_vfo.h"
#define FLUX_RX_MEM_HEADER 12u
#define FLUX_RX_MEM_RECORD 20u
#define FLUX_RX_MEM_LIMIT 1000u
typedef int (*flux_rx_mem_read_t)(void *ctx,uint32_t off,void *out,unsigned n);
typedef struct {
    flux_rx_mem_read_t read;
    void *ctx;
    unsigned count;
} flux_rx_mem_view_t;
typedef struct {
    uint32_t hz;
    uint16_t source_index;
    uint8_t skip;
    char name[13];
} flux_rx_memory_t;
/* Exact object length, CRC and every record verified before publishing view.
 * Source indexes increase strictly; unknown mode/reserved flags rejected.
 * Caller holds immutable backing object for the lifetime of the view. */
int flux_rx_mem_open(flux_rx_mem_view_t *out,flux_rx_mem_read_t read,void *ctx,
    uint32_t len,const flux_vfo_range_t *ranges,unsigned nranges);
int flux_rx_mem_get(const flux_rx_mem_view_t *view,unsigned index,flux_rx_memory_t *out,
    const flux_vfo_range_t *ranges,unsigned nranges);
#endif
