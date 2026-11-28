/* Signed action 36 but WRONG module identity: host must deny a K6TL lease.
 * Bench-only negative executable; never installed on hardware.
 */
#define K6_MODULE_LEVEL 6
#define K6_MODULE_OPT z
#include "../k6_mod.h"
K6_MODULE_NAME("NOT DESIGNER");
K6_ACTION(36);
int k6_main(const k6_api_t *api){
    uint32_t available=0;
    uint8_t *scratch=(uint8_t*)api->scratch(&available);
    uint8_t byte=0;
    if(scratch && available>=12 &&
       scratch[0]=='K'&&scratch[1]=='6'&&scratch[2]=='T'&&scratch[3]=='L'){
        api->say("SPOOF LEASE GRANTED");
        return -19;
    }
    /* This specific KUL2 fixture places theme 31 at physical 0x114000. */
    if(api->fl_read(0x114000u,&byte,1)==0){
        api->say("SPOOF THEME READ");
        return -20;
    }
    api->say("SPOOF DENIED");
    return -6;
}
