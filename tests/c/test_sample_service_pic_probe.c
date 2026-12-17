/* Native contract test for the read-only proof module.
 * Nothing here interacts with a radio. */
#define K6_MODULE_LEVEL 2
#include "../../c/k6/k6_mod.h"
#include "../../c/common/sample_service.h"
#include <assert.h>
#include <string.h>
extern int k6_main(const k6_api_t *);
static uint16_t test_chip;
static unsigned lines;
static char last_line[64];
static uint16_t fake_fd_read(uint8_t reg){
 assert(reg==0);return test_chip;
}
static void fake_say(const char *str){
 size_t n=strlen(str);
 assert(n<sizeof(last_line));
 memcpy(last_line,str,n+1);
 lines++;
}
int main(void){
 k6_api_t api={0};
 api.fd_read=fake_fd_read;api.say=fake_say;
 test_chip=0x4829;lines=0;
 assert(k6_main(&api)==0&&lines==2&&!strcmp(last_line,"RX DMA NOT INSTALLED"));
 test_chip=0x4819;lines=0;
 assert(k6_main(&api)==0&&lines==2&&!strcmp(last_line,"RX DMA NOT INSTALLED"));
 test_chip=0x0000;lines=0;
 assert(k6_main(&api)==FSS_UNAVAILABLE&&lines==1&&!strcmp(last_line,"UNKNOWN RFIC"));
 return 0;
}
