/* Bounded PB7 AF timer pad diagnostic for KD32F328CB.
 * Receive only, no RF, no SPI. Timed TIM17 complementary PWM at one of
 * AF1, AF2, AF10; check GPIOB IDR against TIM17 counter before restoring.
 * Rejects busy timer/pin, resets borrowed TIM17 before releasing clock.
 */
#define K6_MODULE_LEVEL 1
#include "../k6_mod.h"
#define REG(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define G 0x48000400u
#define R 0x40021000u
#define T 0x40014800u
#define PIN (1u<<7)
#define MODE (3u<<14)
#define AF_MASK (15u<<28)
#define T17EN (1u<<18)
static void gpio_set(unsigned on) { REG(G+0x18u)=on?PIN:(PIN<<16); }
static unsigned test_af(unsigned af) {
    uint32_t oldaf=REG(G+0x20u), oldmode=REG(G);
    REG(G+0x20u)=(oldaf&~AF_MASK)|(af<<28);
    REG(G)=(oldmode&~MODE)|(2u<<14);
    unsigned he=0,le=0,hl=0,ll=0,clock=0;
    for(unsigned i=0;i<30000;i++) {
        unsigned before=REG(T+0x24u)&65535u;
        unsigned level=(REG(G+0x10u)&PIN)!=0;
        unsigned after=REG(T+0x24u)&65535u;
        if(after<before||after-before>8) continue;
        if(after>=80u&&after<360u) {if(level)he++;else le++;}
        if(after>=690u&&after<930u) {if(level)hl++;else ll++;}
        clock+=after!=before;
    }
    REG(G)=(REG(G)&~MODE)|(1u<<14);
    REG(G+0x20u)=(REG(G+0x20u)&~AF_MASK)|(oldaf&AF_MASK);
    gpio_set(0);
    if(clock<10) return 0;
    if(he>=10 && ll>=10) return 1;
    if(le>=10 && hl>=10) return 2;
    return 0;
}
int k6_main(const k6_api_t *api) {
    uint32_t mode=REG(G), af=REG(G+0x20u), output=REG(G+0x14u)&PIN;
    uint32_t clk1=REG(R+0x1cu), clk2=REG(R+0x18u);
    if((mode&MODE)!=(1u<<14)|| (clk1&(1u<<1)) || (clk2&T17EN)) {
        api->say("AF probe refused: PB7/TIM busy");return -7;
    }
    gpio_set(1);
    api->delay_us(150);
    unsigned gpio_high=(REG(G+0x10u)&PIN)!=0;
    gpio_set(0);
    api->delay_us(150);
    unsigned gpio_low=(REG(G+0x10u)&PIN)==0;
    api->say(gpio_high&&gpio_low?"PB7 GPIO IDR FOLLOWS":"PB7 GPIO IDR DID NOT FOLLOW");
    REG(R+0x18u)=clk2|T17EN;
    REG(R+0x0cu)|=T17EN;
    REG(R+0x0cu)&=~T17EN;
    REG(T)=0;
    REG(T+0x0cu)=0;
    REG(T+0x28u)=95u;
    REG(T+0x2cu)=999u;
    REG(T+0x34u)=200u;
    REG(T+0x18u)=(6u<<4)|(1u<<3); /* PWM1 20%-peak CH1 complementary output */
    REG(T+0x20u)=1u<<2;             /* complementary CH1NE, no CH1E */
    REG(T+0x44u)=1u<<15;            /* MOE */
    REG(T+0x14u)=1u;
    REG(T)=1u;
    uint32_t before=REG(T+0x24u);
    api->delay_us(730);
    uint32_t after=REG(T+0x24u);
    unsigned tick_ok=(before != after);
    api->say(tick_ok?"TIM17 counter ACTIVE":"TIM17 counter NOT RUNNING");
    unsigned one=test_af(1);
    unsigned two=test_af(2);
    unsigned ten=test_af(10);
    REG(T)=0;
    REG(T+0x0cu)=0;
    REG(T+0x20u)=0;
    REG(T+0x44u)=0;
    REG(R+0x0cu)|=T17EN;
    REG(R+0x0cu)&=~T17EN;
    REG(R+0x18u)=clk2;
    REG(G)=(REG(G)&~MODE)|(mode&MODE);
    REG(G+0x20u)=(REG(G+0x20u)&~AF_MASK)|(af&AF_MASK);
    gpio_set(output!=0);
    api->say(one==1?"PB7 AF1 PWM POSITIVE":one==2?"PB7 AF1 PWM INVERTED":"PB7 AF1 NO PWM");
    api->say(two==1?"PB7 AF2 PWM POSITIVE":two==2?"PB7 AF2 PWM INVERTED":"PB7 AF2 NO PWM");
    api->say(ten==1?"PB7 AF10 PWM POSITIVE":ten==2?"PB7 AF10 PWM INVERTED":"PB7 AF10 NO PWM");
    return (int)((one?1u:0u)|(two?2u:0u)|(ten?4u:0u));
}
