/* Host-only U2M compatibility test with synthetic samples. */
#include "uv21_mod.h"
#include <assert.h>
#include <string.h>
extern int um_main(const um_api_t *,uint8_t *,uint32_t);
static unsigned reports;
static char last[64];
static void fake_say(const char *msg){
 size_t n=strlen(msg);assert(n<sizeof(last));
 memcpy(last,msg,n+1);reports++;
}
int main(void){
 um_api_t api={0};api.abi=2;api.level=1;api.say=fake_say;
 uint32_t arena[128]={0};
 assert(um_main(&api,(uint8_t*)arena,sizeof(arena))==0);
 assert(reports==3&&!strcmp(last,"MCU PCM NOT PROVEN"));
 reports=0;api.abi=1;
 assert(um_main(&api,(uint8_t*)arena,sizeof(arena))==-1&&!reports);
 api.abi=2;
 assert(um_main(&api,(uint8_t*)arena,100)==-1);
 return 0;
}
