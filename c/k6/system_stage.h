/* Research-only typed theme upload staging. No executable entry or publish API. */
#ifndef FLUX_SYSTEM_STAGE_H
#define FLUX_SYSTEM_STAGE_H
#include "system_page.h"
#define KST_MAX 8216u
/* Volatile transaction. Reset/abort always revokes authorization; no on-flash
 * commit marker is interpreted on reboot. Caller owns exclusive cable/flash
 * lease for entire transaction; never coexist with legacy system install. */
typedef struct { const kl_flash_t *fl; unsigned total,next,serial; uint8_t state,slot; } kst_t;
void kst_abort(kst_t *s);
int kst_begin(kst_t *s,const kl_flash_t *fl,unsigned total);
int kst_append(kst_t *s,unsigned off,const void *data,unsigned n);
int kst_verify(kst_t *s,unsigned highwater);
/* Read only tag-verified theme payload, not envelope, in <=64 B chunks.
 * Inner K6T structure still needs the Designer parser. No persistent commit. */
int kst_read(kst_t *s,unsigned off,void *dst,unsigned n);
#endif
