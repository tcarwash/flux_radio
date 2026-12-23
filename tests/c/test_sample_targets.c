#include "sample_targets.h"
#ifdef FST_TARGET_TEST
#define assert(x) do { if(!(x)) __builtin_trap(); } while(0)
#else
#include <assert.h>
#include <stdio.h>
#endif
int main(void){
 fst_descriptor d={0};fst_request r={0};
 assert(fst_describe(FST_K6_FD6818B,FST_GP0_IF,&d)==0);
 assert(d.chip_id==0x4829&&d.rate_min_hz==80000&&
        d.rate_max_hz==96000&&d.flags&FST_PATH_BOARD_VERIFIED);
 assert(fst_describe(FST_K6_ORANGE_FD6818,FST_GP0_IF,&d)==0);
 assert(d.chip_id==0x4819&&d.nominal_rate_hz==89000);
 assert(fst_describe(FST_UV21_V4,FST_MCU_RX_AUDIO,&d)==FST_UNQUALIFIED);
 assert(fst_describe(FST_UV21_V4,FST_GP0_IF,&d)==FST_NO_PATH);
 assert(fst_describe(FST_UV21_V4,FST_ADC_VOX_DIAG,&d)==0);
 assert(d.nominal_rate_hz==0);
 assert(fst_describe(FST_UV21_V4,FST_EXTERNAL_USB_AF,&d)==0);
 assert(d.nominal_rate_hz==48000&&d.flags&FST_PATH_OFFBOARD);
 assert(fst_describe(9,FST_GP0_IF,&d)==FST_WRONG_BOARD);
 assert(fst_describe(FST_K6_ORANGE_FD6818,FST_GP0_IF,0)==FST_BAD_REQUEST);
 r=(fst_request){FST_K6_ORANGE_FD6818,0x4829,FST_GP0_IF,0,1,1};
 assert(fst_admit(&r,&d)==FST_WRONG_BOARD);
 r.observed_chip=0x4819;r.backend_installed=0;
 assert(fst_admit(&r,&d)==FST_NOT_INSTALLED);
 r.backend_installed=1;r.runtime_qualified=0;
 assert(fst_admit(&r,&d)==FST_NOT_INSTALLED);
 r.runtime_qualified=1;
 assert(fst_admit(&r,&d)==0&&d.board==FST_K6_ORANGE_FD6818);
 r=(fst_request){FST_UV21_V4,0x4829,FST_EXTERNAL_USB_AF,0,1,1};
 assert(fst_admit(&r,&d)==FST_OFFBOARD_ONLY);
 r.caller_offboard=1;
 assert(fst_admit(&r,&d)==0);
 r.source=FST_ADC_VOX_DIAG;
 assert(fst_admit(&r,&d)==FST_UNQUALIFIED);
 r.source=FST_MCU_RX_AUDIO;
 assert(fst_admit(&r,&d)==FST_UNQUALIFIED);
 r.source=FST_GP0_IF;
 assert(fst_admit(&r,&d)==FST_NO_PATH);
#ifndef FST_TARGET_TEST
 puts("PASS: target discovery and fail-closed admission");
#endif
 return 0;
}
