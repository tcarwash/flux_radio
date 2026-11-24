/* Temporary, receive-only PB7 flashlight PWM experiment. No RF or SPI writes.
 * TIM17_CH1N on AF2 is a hypothesis, tested through the GPIO input pad.
 * Refuse if TIM17 is owned; restore PB7 and timer clock on every normal exit.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 6
#define K6_MODULE_OPT z
#include "../k6_mod.h"
K6_MODULE_NAME("LED DEMO");
#define REG(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define GPIO 0x48000400u
#define RCC 0x40021000u
#define TIM 0x40014800u
#define LED (1u<<7)
#define EN (1u<<18)
#define MODE (3u<<14)
#define AF (15u<<28)

static void set_gpio(unsigned on) {REG(GPIO+0x18)=on?LED:LED<<16;}
static void reset_timer(void) {
    REG(RCC+0x0c)|=EN;
    REG(RCC+0x0c)&=~EN;
}
static unsigned duty(unsigned phase) {
    /* Four-second perceptual breathing: 2 s up and 2 s down. */
    unsigned x=phase; while(x>=400u)x-=400u;
    if(x>200u) x=400u-x;
    return (x*x*41u+32768u)>>16; /* CCR of 25/250 = 10% */
}
static void show(const k6_api_t *api,const char *mode,const char *pattern) {
    api->lcd_text(0,"LED DEMO - PB7");
    api->lcd_text(1,mode);
    api->lcd_text(2,pattern);
    api->lcd_text(3,"Peak 10% duty");
    api->lcd_text(4,"Any key exits");
    api->lcd_flush();
}
/* Confirm high and low at expected timer phases without aliasing on edges. */
static int pad_matches(void) {
    unsigned hi=0,lo=0,bad=0;
    for(unsigned i=0;i<8000;i++){
        unsigned a=REG(TIM+0x24)&0xffff;
        unsigned pin=REG(GPIO+0x10)&LED;
        unsigned b=REG(TIM+0x24)&0xffff;
        if(a> b || b-a>2)continue;
        if(a>=4 && b<=20){if(pin)hi++;else bad++;}
        if(a>=35 && b<=240){if(!pin)lo++;else bad++;}
    }
    return hi>5 && lo>5 && bad==0;
}
int k6_main(const k6_api_t *api) {
    uint32_t m=REG(GPIO), af=REG(GPIO+0x20), od=REG(GPIO+0x14)&LED;
    if((m&MODE)!=(1u<<14) || REG(RCC+0x18)&EN){
        show(api,"TIM17 or PB7 busy","No change");
        api->delay_us(1000000);return -7;
    }
    /* Preserve GPIO state; only touch PB7, only borrow a disabled timer. */
    set_gpio(0);
    REG(RCC+0x18)|=EN;
    reset_timer();
    REG(TIM+0x28)=95; /* 96 MHz / 96 = 1 MHz */
    REG(TIM+0x2c)=249;
    REG(TIM+0x34)=25;
    REG(TIM+0x18)=(7u<<4)|(1u<<3); /* PWM2, preload; complementary high while CNT<CCR */
    REG(TIM+0x20)=1u<<2; /* CC1NE only */
    REG(TIM+0x44)=1u<<15; /* MOE */
    REG(TIM+0x14)=1;
    REG(TIM+0x00)=1;
    REG(GPIO+0x20)=(REG(GPIO+0x20)&~AF)|(2u<<28);
    REG(GPIO)=(REG(GPIO)&~MODE)|(2u<<14);
    int pwm=pad_matches();
    if(!pwm){
        REG(GPIO)=(REG(GPIO)&~MODE)|(1u<<14);
        REG(GPIO+0x20)=(REG(GPIO+0x20)&~AF)|(af&AF);
        set_gpio(0);reset_timer();REG(RCC+0x18)&=~EN;
    }
    api->say(pwm?"PB7 AF2 TIM17 pad PWM PASS":"PB7 AF2 pad test FAIL; software PWM");
    const char *mode=pwm?"Hardware PWM PASS":"Software PWM fallback";
    show(api,mode,"Breathing (8 sec)");
    /* Release the launch key before accepting cancellation. */
    unsigned released=0;
    for(unsigned t=0;t<1400;t++){
        if(km_power_switch_off())break;
        if(!api->key_down())released=1;
        else if(released)break;
        unsigned v;
        if(t<800)v=duty(t);
        else if(t<1100){unsigned p=t-800; if(p>=150)p-=150;v=(p<12||(p>=23&&p<35))?25:0;}
        else {unsigned p=t-1100; if(p>=150)p-=150;v=(p<10)?25:0;}
        if(t==800)show(api,mode,"Heartbeat (3 sec)");
        if(t==1100)show(api,mode,"Beacon (3 sec)");
        if(pwm){
            REG(TIM+0x34)=v;
            api->delay_us(10000);
        }else{
            /* 1 kHz blocking PWM only for this bounded demo, not production. */
            for(unsigned i=0;i<10;i++){
                if(v){set_gpio(1);api->delay_us(v*4u);}
                set_gpio(0);api->delay_us(1000u-v*4u);
            }
        }
    }
    set_gpio(0);
    REG(GPIO)=(REG(GPIO)&~MODE)|(m&MODE);
    REG(GPIO+0x20)=(REG(GPIO+0x20)&~AF)|(af&AF);
    if(pwm){reset_timer();REG(RCC+0x18)&=~EN;}
    set_gpio(od!=0);
    return pwm?1:0;
}
