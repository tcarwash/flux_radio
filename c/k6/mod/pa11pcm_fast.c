/* Reduced-settling variant (bench-validated quiet RMS at 3072) of the validated PA11 receive-only sampler. */
#define K6_MODULE_LEVEL 2
#define PA11_PCM_DROP 3072u
#include "pa11pcm.c"
