#include "sample_rx_target_bind.h"
#include <assert.h>
/* Admission happens before the platform callback is accessed; a null
 * platform cannot accidentally touch hardware during refusal. */
int main(void){
 grb_backend b={0};
 uint32_t raw[256]={0};
 assert(grb_init_target(&b,0,0,0,FST_UV21_V4,0x4829,1,
                        0x20002000,raw,0x08010001,89000)==FSS_UNAVAILABLE);
 assert(grb_init_target(&b,0,0,0,FST_K6_ORANGE_FD6818,0x4829,1,
                        0x20002000,raw,0x08010001,89000)==FSS_UNAVAILABLE);
 assert(grb_init_target(&b,0,0,0,FST_K6_FD6818B,0x4819,1,
                        0x20002000,raw,0x08010001,89000)==FSS_UNAVAILABLE);
 assert(grb_init_target(&b,0,0,0,FST_K6_ORANGE_FD6818,0x4819,0,
                        0x20002000,raw,0x08010001,89000)==FSS_UNAVAILABLE);
 assert(grb_init_target(&b,0,0,0,FST_K6_ORANGE_FD6818,0x4819,1,
                        0x20002000,raw,0x08010001,78000)==FSS_INVALID);
 /* A valid chip/board pair reaches init, which rejects missing hooks. */
 assert(grb_init_target(&b,0,0,0,FST_K6_ORANGE_FD6818,0x4819,1,
                        0x20002000,raw,0x08010001,89000)==FSS_INVALID);
 assert(grb_init_target(&b,0,0,0,FST_K6_FD6818B,0x4829,1,
                        0x20002000,raw,0x08010001,89000)==FSS_INVALID);
 return 0;
}
