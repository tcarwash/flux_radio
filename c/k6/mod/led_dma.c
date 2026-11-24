/* Bounded nonblocking flashlight PWM proof, receive-only. Timer/DMA route
 * hypotheses are tested against SRAM before allowing any GPIO writes.
 * No RF writes, interrupt changes, remaps or persistent writes by this module.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 6
#define K6_MODULE_OPT z
#include "../k6_mod.h"
K6_MODULE_NAME("LED DMA");
#define R(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define RCC 0x40021000u
#define GPIO 0x48000400u
#define TIM 0x40014400u
#define DMA 0x40020000u
#define CH(n) (DMA+8u+20u*((n)-1u))
#define TEN (1u<<17)
#define LED (1u<<7)
#define OFF (LED<<16)
#define UDE (1u<<8)
#define CCDE (1u<<9)
#define CFG ((2u<<8)|(2u<<10)|(1u<<7)) /* 32 bit, MINC, low priority */
#define N 64u
static void screen(const k6_api_t *a,const char *s,const char *t) {
    a->lcd_text(0,"LED DMA - TIM16");
    a->lcd_text(1,s);a->lcd_text(2,t);
    a->lcd_text(3,"Any key exits");
    a->lcd_flush();
}
static void stop(uint32_t ch) {
    R(TIM)=0;R(TIM+12)=0;R(ch)=0;
}
static void timer(void) {
    R(TIM)=0;R(TIM+12)=0;R(TIM+0x20)=0;
    R(TIM+0x28)=95;R(TIM+0x2c)=999;
    R(TIM+0x18)=1u<<3; /* compare preload, output frozen, no AF pin */
    R(TIM+0x34)=100;R(TIM+0x14)=1;
    R(TIM+0x10)=0;R(TIM+0x24)=900;
}
static void clear(unsigned n){R(DMA+4)=15u<<(4u*(n-1u));}
static unsigned probe(const k6_api_t *a,unsigned n,volatile uint32_t *mem,unsigned req){
    uint32_t ch=CH(n);
    timer();clear(n);
    R(ch+8)=GPIO+0x10;R(ch+12)=(uintptr_t)mem;R(ch+4)=N;
    R(ch)=CFG|1;R(TIM+12)=req;
    a->delay_us(3000);
    if(R(ch+4)!=N){stop(ch);clear(n);return 0;}
    R(TIM)=1;
    a->delay_us(8000);
    R(TIM)=0;R(TIM+12)=0;
    unsigned left=R(ch+4);
    a->delay_us(3000);
    unsigned result=R(ch+4)==left?N-left:0;
    stop(ch);clear(n);
    return result;
}
static int matches(unsigned v){
    unsigned hi=0,lo=0,bad=0;
    for(unsigned i=0;i<24000;i++){
        unsigned a=R(TIM+0x24)&0xffff;
        unsigned pin=R(GPIO+0x10)&LED;
        unsigned b=R(TIM+0x24)&0xffff;
        if(b<a||b-a>4)continue;
        if(a>=20&&b+20<v){if(pin)hi++;else bad++;}
        else if(a>=v+20&&b<980){if(!pin)lo++;else bad++;}
    }
    return hi>10&&lo>10&&bad==0;
}
static void digits(char *p,unsigned v){const char *h="0123456789ABCDEF";p[0]=h[(v>>4)&15];p[1]=h[v&15];}
static unsigned duty(unsigned t){
    if(t>=800)t-=800;else if(t>=400)t-=400;
    if(t>200)t=400-t;
    return (t*t*328u+32768u)>>16;
}
static void level(volatile uint32_t *mem,unsigned v){
    mem[0]=v?LED:OFF; /* single aligned store; zero duty is truly off */
    R(TIM+0x34)=v<5?5:v;
}
int k6_main(const k6_api_t *a){
    uint32_t ahb=R(RCC+0x14),apb=R(RCC+0x18),room=0;
    uint32_t od=R(GPIO+0x14)&LED;
    volatile uint32_t *mem=a->scratch(&room);
    if((apb&TEN)||(R(GPIO)&(3u<<14))!=(1u<<14)||room<N*4||((uintptr_t)mem&3)){
        screen(a,"TIM16/PB7 busy","No changes");a->delay_us(2000000);return -7;
    }
    R(RCC+0x14)=ahb|1u;
    /* No DMA channel ownership assumptions while another transfer is live. */
    for(unsigned n=1;n<=7;n++)if(R(CH(n))&1){
        if(!(ahb&1))R(RCC+0x14)&=~1u;
        screen(a,"DMA busy","No changes");a->delay_us(2000000);return -8;
    }
    R(RCC+0x18)=apb|TEN;
    R(RCC+12)|=TEN;R(RCC+12)&=~TEN;
    unsigned selected=0;
    uint32_t saved[4];
    for(unsigned n=3;n<=4;n++){
        uint32_t ch=CH(n);
        if(R(DMA)&(15u<<(4u*(n-1u))))continue;
        for(unsigned i=0;i<4;i++)saved[i]=R(ch+4*i);
        unsigned u=probe(a,n,mem,UDE),c=probe(a,n,mem,CCDE);
        unsigned both=probe(a,n,mem,UDE|CCDE);
        char msg[]="CH0 U00 C00 B00";
        msg[2]='0'+n;
        digits(msg+5,u);
        digits(msg+9,c);
        digits(msg+13,both);
        a->say(msg);
        if(u>=7&&u<=10&&c>=7&&c<=10&&both>=14&&both<=20){
            selected=n;break;
        }
        for(unsigned i=1;i<4;i++)R(ch+4*i)=saved[i];
        R(ch)=saved[0];
    }
    int ret=-9;
    if(selected){
        uint32_t ch=CH(selected);
        R(GPIO+0x18)=OFF;
        timer();clear(selected);
        mem[0]=LED;mem[1]=OFF;
        R(ch+8)=GPIO+0x18;R(ch+12)=(uintptr_t)mem;R(ch+4)=2;
        R(ch)=CFG|(1u<<4)|(1u<<5)|1u;
        R(TIM+12)=UDE|CCDE;R(TIM)=1;
        a->delay_us(10000);
        if(matches(100)){
            level(mem,200);a->delay_us(10000);
            if(matches(200)){
                ret=1;
                screen(a,selected==3?"DMA CH3 PASS":"DMA CH4 PASS","20% fixed - 2 sec");
                a->delay_us(2000000); /* no CPU GPIO writes */
                screen(a,"Autonomous PWM","20% breathing x3");
                unsigned released=0;
                for(unsigned t=0;t<1200;t++){
                    if(km_power_switch_off())break;
                    if(!a->key_down())released=1;else if(released)break;
                    level(mem,duty(t));a->delay_us(10000);
                }
            }
        }
        stop(ch);R(GPIO+0x18)=od?LED:OFF;clear(selected);
        for(unsigned i=1;i<4;i++)R(ch+4*i)=saved[i];
        R(ch)=saved[0];
    }
    R(TIM)=0;R(TIM+12)=0;R(RCC+12)|=TEN;R(RCC+12)&=~TEN;
    R(RCC+0x18)&=~TEN;
    if(!(ahb&1))R(RCC+0x14)&=~1u;
    if(ret<0){
        screen(a,selected?"GPIO phase FAIL":"DMA route FAIL","No PWM enabled");
        a->delay_us(4000000);
    }
    return ret;
}
