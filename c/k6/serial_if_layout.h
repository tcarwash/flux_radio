/* Shared IQ overlay memory contract. SPDX-License-Identifier: MIT */
#ifndef K6_SERIAL_IF_LAYOUT_H
#define K6_SERIAL_IF_LAYOUT_H
/* Standalone diagnostic engine retains its original larger ring. */
#ifdef K6_IQ_PAGE
#define K6_IF_RING_BYTES 4096u
#define K6_IF_SCRATCH_BYTES 6912u
#else
#define K6_IF_RING_BYTES 8192u
#define K6_IF_SCRATCH_BYTES 11000u
#endif
/* Raw mode uses two 264-byte TX slots and 2048 population counts.
 * Streaming uses eight 264-byte TX slots. These lifetimes are exclusive. */
_Static_assert((K6_IF_RING_BYTES & (K6_IF_RING_BYTES-1))==0, "DMA ring power of two");
_Static_assert(K6_IF_RING_BYTES % 64==0, "DMA ring count alignment");
_Static_assert(K6_IF_SCRATCH_BYTES >= K6_IF_RING_BYTES+528+2048, "raw capture bounds");
_Static_assert(K6_IF_SCRATCH_BYTES >= K6_IF_RING_BYTES+8*264, "IQ queue bounds");
#endif
