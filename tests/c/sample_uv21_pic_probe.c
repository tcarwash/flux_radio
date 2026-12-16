/* UV-21 U2M read-only sample-service ABI proof, no capture or RF writes.
 * Uses the same portable C core as K6, but never treats BK4829 as
 * FD6818B K6 hardware. Not installed or flashed. SPDX-License-Identifier: MIT */
#include "uv21_mod.h"
#include "../../c/common/sample_service.c"
#include "../../c/common/sample_targets.c"
void __aeabi_memclr4(void *p,unsigned n){
 volatile unsigned char *b=p;while(n--)*b++=0;
}
int um_main(const um_api_t *api,uint8_t *ram,uint32_t ram_len){
 if(!api||!api->say||api->abi!=2||!ram||ram_len<256||
    ((uintptr_t)ram&3u))return -1;
 fst_descriptor d;
 if(fst_describe(FST_UV21_V4,FST_EXTERNAL_USB_AF,&d)!=FST_OK)
    return -2;
 fst_request on_mcu={FST_UV21_V4,FST_CHIP_UV21_BK4829,
                     FST_MCU_RX_AUDIO,0,0,0};
 if(fst_admit(&on_mcu,&d)!=FST_UNQUALIFIED)return -3;
 fst_request from_host={FST_UV21_V4,FST_CHIP_UV21_BK4829,
                        FST_EXTERNAL_USB_AF,0,1,1};
 if(fst_admit(&from_host,&d)!=FST_OFFBOARD_ONLY)return -4;
 /* Exercise the portable C sample queue in provided, zeroed U2M arena.
  * This is synthetic data only, NOT captured received audio. */
 fss_service *s=(fss_service*)ram;
 unsigned offset=(sizeof(fss_service)+3u)&~3u;
 int16_t *fifo=(int16_t*)(ram+offset);
 if(ram_len<offset+sizeof(int16_t)*4u)return -5;
 fss_config cfg={8000,4,FSS_PCM16,FST_EXTERNAL_USB_AF};
 int16_t in[4]={11,22,33,44},out[4]={0};fss_block blk;
 uint32_t lease=0;
 if(fss_start(s,7,&cfg,fifo,4,1,&lease)!=FSS_OK)return -6;
 if(fss_push(s,lease,0,in,4)!=FSS_OK)return -7;
 if(fss_read(s,lease,&blk,out,4)!=FSS_OK)return -8;
 if(fss_stop(s,lease)!=FSS_OK||blk.gap_frames||out[3]!=44)return -9;
 api->say("SAMPLE ABI READY");
 api->say("USB AF HOST ONLY");
 api->say("MCU PCM NOT PROVEN");
 return 0;
}
