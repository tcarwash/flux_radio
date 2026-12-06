/* Experimental GP0 post-decimator voice leveler. 80 PCM samples/10ms.
 * NOT a noise reducer; no ISR work, floating point, heap or 64-bit math.
 * Default-off in Sotto module builds. Licensed under MIT.
 */
#ifndef FLUX_SOTTO_GP0_AGC_H
#define FLUX_SOTTO_GP0_AGC_H
#include <stdint.h>
#define GP0_AGC_BLOCK 80u
#define GP0_AGC_TOP 18000u
#define GP0_AGC_QUIET_AVG 1100u
#define GP0_AGC_MIN 128u
#define GP0_AGC_MAX 1024u
typedef struct { uint16_t gain_q8; } gp0_agc_t;
static inline void gp0_agc_init(gp0_agc_t *s){s->gain_q8=256u;}
/* The ring block belongs exclusively to foreground while encode runs.
 * Fast downward gain follows peaks; upward gain settles over about 0.2s.
 * No boost applied to quiet inputs before the voice threshold is crossed.
 * Soft release toward unity prevents a noise-floor surge after speech.
 */
static inline void gp0_agc_block(gp0_agc_t *s,int16_t *x){
    uint32_t sum=0u,peak=0u,want,g;
    unsigned i;
    for(i=0;i<GP0_AGC_BLOCK;i++){
        int32_t v=x[i];
        uint32_t m=(uint32_t)(v<0?-v:v);
        sum+=m;
        if(m>peak)peak=m;
    }
    want=(GP0_AGC_TOP*256u)/(peak+1u);
    /* Suppress upward noise gain on quiet blocks, but still limit spikes. */
    if(sum < GP0_AGC_QUIET_AVG*GP0_AGC_BLOCK && want>256u)want=256u;
    if(want<GP0_AGC_MIN)want=GP0_AGC_MIN;
    if(want>GP0_AGC_MAX)want=GP0_AGC_MAX;
    g=s->gain_q8;
    if(want<g)g=want; /* attack: remove excess gain immediately */
    else if(want>g)g+=(want-g+7u)/8u; /* release: gentle increase */
    s->gain_q8=(uint16_t)g;
    for(i=0;i<GP0_AGC_BLOCK;i++){
        int32_t a=((int32_t)x[i]*(int32_t)g)>>8;
        /* Mathematically bounded: g*peak/256 <= max(peak,18000).
         * The no-boost quiet gate never increases input peaks. */
        x[i]=(int16_t)a;
    }
}
#endif
