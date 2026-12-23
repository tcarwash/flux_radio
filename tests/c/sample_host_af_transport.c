/* Host-only USB receive-audio transport; stdin and stdout are PCM blocks.
 * No radio serial, USB control, sound card, NOR, or transmit access.
 * SPDX-License-Identifier: MIT */
#include "sample_targets.h"
#include "sample_service.h"
#include <stdint.h>
#include <stdio.h>
int main(void) {
 fst_request req={FST_UV21_V4,FST_CHIP_UV21_BK4829,
                  FST_EXTERNAL_USB_AF,1,1,1};
 fst_descriptor desc;
 if(fst_admit(&req,&desc)!=FST_OK)return 2;
 fss_config cfg={8000,80,FSS_PCM16,FST_EXTERNAL_USB_AF};
 fss_service service={0};int16_t queue[320],in[80],out[80];
 uint32_t lease=0,index=0;fss_block block;
 if(fss_start(&service,0x217u,&cfg,queue,320,4,&lease)!=FSS_OK)return 3;
 for(;;){
    size_t got=fread(in,sizeof(*in),80,stdin);
    if(got==0&&feof(stdin))break;
    if(got!=80||index>UINT32_MAX-80)return 4;
    if(fss_push(&service,lease,index,in,80)!=FSS_OK)return 5;
    if(fss_read(&service,lease,&block,out,80)!=FSS_OK||
       block.gap_frames||block.first_frame!=index||block.frames!=80)
       return 6;
    uint32_t header[3]={block.first_frame,block.gap_frames,block.frames};
    if(fwrite(header,sizeof(uint32_t),3,stdout)!=3||
       fwrite(out,sizeof(*out),80,stdout)!=80)return 7;
    index+=80;
 }
 if(service.lost_frames||fss_stop(&service,lease)!=FSS_OK)return 8;
 return 0;
}
