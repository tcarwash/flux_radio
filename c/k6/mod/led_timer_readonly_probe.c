/* Read-only Cortex-M0 flashlight timer/GPIO diagnostic, no radio TX.
 * Never writes peripherals or SPI; suitable for an isolated RAM module.
 */
#define K6_MODULE_LEVEL 1
#include "../k6_mod.h"
#define REG(addr) (*(volatile const uint32_t *)(uintptr_t)(addr))
#define GPIOB 0x48000400u
#define RCC_APB1ENR 0x4002101cu
#define RCC_APB2ENR 0x40021018u
#define TIM3 0x40000400u
#define TIM17 0x40014800u
int k6_main(const k6_api_t *api) {
    uint32_t mode=(REG(GPIOB+0x00u)>>(7u*2u))&3u;
    uint32_t af=(REG(GPIOB+0x20u)>>(7u*4u))&15u;
    if(mode==1u) api->say("PB7 GPIO output"); else
    if(mode==2u) api->say("PB7 alternate output"); else
    if(mode==0u) api->say("PB7 input"); else api->say("PB7 analog");
    switch(af) {
      case 1:api->say("PB7 AF1");break;
      case 2:api->say("PB7 AF2");break;
      case 10:api->say("PB7 AF10");break;
      default:api->say("PB7 other AF");break;
    }
    if(REG(RCC_APB1ENR)&(1u<<1)) {
        api->say("TIM3 clock ON");
        if(REG(TIM3)&1u)api->say("TIM3 CEN active");
        else api->say("TIM3 stopped");
        if(REG(TIM3+0x40u)>0u)api->say("TIM3 CCR4 nonzero");
        else api->say("TIM3 CCR4 zero");
    } else api->say("TIM3 clock OFF");
    if(REG(RCC_APB2ENR)&(1u<<18))api->say("TIM17 clock ON");
    else api->say("TIM17 clock OFF");
    if(REG(GPIOB+0x10u)&(1u<<7)) api->say("PB7 pin HIGH");
    else api->say("PB7 pin LOW");
    return 0;
}
