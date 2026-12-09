/* TEST-ONLY synthetic CW decoder entrypoint: one shared source using
 * native K6M or U2M ABI. NO RF capture, synthetic voice or transmitter.
 * Never include this in a physical module catalog. SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 2
#include "../../c/common/flux_module_port.h"
#include "../../c/common/flux_cwid.c"
static int probe(const radio_api_t *api) {
    if(!api || !api->say)return -1;
    cw_t cw;
    cw_init(&cw);
    char call[11];
    uint8_t flags=0;
    int n=cw_call("DE WA7ABC/R TEST",call,&flags);
    if(n!=8 || flags!=CW_CALL_R || cw.wpm!=0)return -4;
    api->say("CW test synthetic shared decoder ok");
    return n;
}
FLUX_PORTABLE_MODULE(probe)
