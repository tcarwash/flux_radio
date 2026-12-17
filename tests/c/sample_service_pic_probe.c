/* Offline K6 PIC ABI feasibility probe. Not a production module.
 * Calls only fd_read and say; never installs DMA, TX, RF writes, keys, or IRQs.
 * Tests shared core in the existing K6M position-independent loader.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#define K6_MODULE_OPT z
#include "../../c/k6/k6_mod.h"
#include "../../c/common/sample_service.c"
#include "../../c/common/sample_targets.c"
K6_MODULE_NAME("SAMPLE CORE");
/* The PIC module linker carries no compiler-rt; provide the bounded
 * zeroing helper emitted by Thumbv6-M for stack-only state. */
void __aeabi_memclr4(void *p, unsigned n) {
 volatile unsigned char *q=(volatile unsigned char*)p;
 while(n--)*q++=0;
}
int k6_main(const k6_api_t *api) {
 if(!api||!api->fd_read||!api->say)return -1;
 uint16_t id=(uint16_t)api->fd_read(0);
 uint8_t board=id==FST_CHIP_FD6818B?FST_K6_FD6818B:
               id==FST_CHIP_FD6818?FST_K6_ORANGE_FD6818:0;
 fst_descriptor desc;
 if(!board||fst_describe(board,FST_GP0_IF,&desc)!=FST_OK){
     api->say("UNKNOWN RFIC");
     return FSS_UNAVAILABLE;
 }
 fss_service svc={0};
 fss_config cfg={8000,4,FSS_PCM16,FST_GP0_IF};
 int16_t fifo[4]={0},input[4]={11,22,33,44},output[4]={0};
 fss_block blk;
 uint32_t lease=0;
 if(fss_start(&svc,1,&cfg,fifo,4,1,&lease)!=FSS_OK)return -2;
 if(fss_push(&svc,lease,0,input,4)!=FSS_OK)return -3;
 if(fss_read(&svc,lease,&blk,output,4)!=FSS_OK)return -4;
 if(fss_stop(&svc,lease)!=FSS_OK)return -5;
 if(blk.flags||blk.gap_frames||output[3]!=44)return -6;
 api->say(id==FST_CHIP_FD6818B?"K6 B SAMPLE CORE":"ORANGE SAMPLE CORE");
 api->say("RX DMA NOT INSTALLED");
 return 0;
}
