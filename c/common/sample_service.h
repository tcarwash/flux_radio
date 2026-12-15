/* Portable sample service core; proposed internal contract, not a published module ABI.
 * All calls serialized by host (foreground or bounded critical section).
 * No hardware, IRQ installation, heap, or global storage. SPDX-License-Identifier: MIT */
#ifndef FLUX_SAMPLE_SERVICE_H
#define FLUX_SAMPLE_SERVICE_H
#include <stdint.h>
#include <stddef.h>
enum { FSS_PCM16=1, FSS_IQ16=2 };
enum { FSS_OK=0, FSS_EMPTY=1, FSS_DROPPED=2, FSS_INVALID=-1,
       FSS_BUSY=-2, FSS_STALE=-3, FSS_UNAVAILABLE=-4, FSS_EXHAUSTED=-5 };
enum { FSS_MAX_BLOCKS=4, FSS_MAX_FRAMES=80, FSS_GAP=1 };
typedef struct {
    uint32_t rate_hz;
    uint16_t frames;
    uint8_t format, source;
} fss_config;
typedef struct {
    uint32_t first_frame, gap_frames;
    uint16_t frames, flags;
} fss_block;
typedef struct {
    uint32_t next_frame, delivered_frames, lost_frames;
    uint32_t generation, owner;
    fss_config config;
    int16_t *storage;
    fss_block meta[FSS_MAX_BLOCKS];
    uint8_t slots, read, count;
} fss_service;
/* Initialize once; storage is host-owned and valid through stop. */
int fss_start(fss_service *s, uint32_t owner, const fss_config *cfg,
              int16_t *storage, size_t words, uint8_t slots, uint32_t *lease);
int fss_stop(fss_service *s, uint32_t lease);
/* Producer passes absolute frame index within this lease, including hardware gaps.
 * Whole blocks only. Full queue drops newest block, preserving older unread data. */
int fss_push(fss_service *s, uint32_t lease, uint32_t first, const int16_t *data,
             uint16_t frames);
/* Consumer receives copied block and discontinuity from last delivered frame.
 * A too-small output leaves the block queued. */
int fss_read(fss_service *s, uint32_t lease, fss_block *meta,
             int16_t *out, size_t words);
#endif
