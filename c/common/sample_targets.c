/* SPDX-License-Identifier: MIT */
#include "sample_targets.h"
int fst_describe(uint8_t board,uint8_t source,fst_descriptor *out){
 if(!out)return FST_BAD_REQUEST;
 fst_descriptor d={0};
 d.abi=FST_ABI_VERSION;d.board=board;d.source=source;
 if(board==FST_K6_FD6818B||board==FST_K6_ORANGE_FD6818){
   d.chip_id=(uint16_t)(board==FST_K6_FD6818B?
                        FST_CHIP_FD6818B:FST_CHIP_FD6818);
   if(source==FST_GP0_IF){
     d.flags=FST_PATH_CANDIDATE|FST_PATH_BOARD_VERIFIED;
     d.nominal_rate_hz=89000;d.rate_min_hz=80000;d.rate_max_hz=96000;
   }else return FST_NO_PATH;
 }else if(board==FST_UV21_V4){
   d.chip_id=FST_CHIP_UV21_BK4829;
   if(source==FST_EXTERNAL_USB_AF){
     d.flags=FST_PATH_BOARD_VERIFIED|FST_PATH_OFFBOARD;
     d.nominal_rate_hz=48000;d.rate_min_hz=8000;d.rate_max_hz=48000;
   }else if(source==FST_ADC_VOX_DIAG){
     d.flags=FST_PATH_CANDIDATE|FST_PATH_DIAGNOSTIC;
     /* No coherent sample-rate claim for the existing bounded probe. */
   }else if(source==FST_MCU_RX_AUDIO)
     return FST_UNQUALIFIED;
   else return FST_NO_PATH;
 }else return FST_WRONG_BOARD;
 *out=d;
 return FST_OK;
}
int fst_admit(const fst_request *r,fst_descriptor *out){
 if(!r||!out)return FST_BAD_REQUEST;
 fst_descriptor d;
 int result=fst_describe(r->board,r->source,&d);
 if(result)return result;
 if(r->observed_chip!=d.chip_id)return FST_WRONG_BOARD;
 if(d.flags&FST_PATH_DIAGNOSTIC)return FST_UNQUALIFIED;
 if(d.flags&FST_PATH_OFFBOARD){
   if(!r->caller_offboard)return FST_OFFBOARD_ONLY;
 }else if(r->caller_offboard)return FST_NO_PATH;
 if(!r->backend_installed||!r->runtime_qualified)return FST_NOT_INSTALLED;
 *out=d;
 return FST_OK;
}
