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
#define T16 0x40014400u
#define T15 0x40014000u
#define T3 0x40000400u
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
    a->lcd_text(0,"LED DMA - ROUTES");
    a->lcd_text(1,s);a->lcd_text(2,t);
    a->lcd_text(3,"Any key exits");
    a->lcd_flush();
}
static void stop(uint32_t tim,uint32_t ch) {
    R(tim)=0;R(tim+12)=0;R(ch)=0;
}
static void timer(uint32_t tim) {
    R(tim)=0;R(tim+12)=0;R(tim+0x20)=0;
    R(tim+0x28)=95;R(tim+0x2c)=999;
    R(tim+0x18)=1u<<3; /* compare preload, output frozen, no AF pin */
    R(tim+0x34)=100;R(tim+0x14)=1;
    R(tim+0x10)=0;R(tim+0x24)=900;
}
static void clear(unsigned n){R(DMA+4)=15u<<(4u*(n-1u));}
static unsigned probe(const k6_api_t *a,uint32_t tim,unsigned n,volatile uint32_t *mem,unsigned req){
    uint32_t ch=CH(n);
    timer(tim);clear(n);
    R(ch+8)=GPIO+0x10;R(ch+12)=(uintptr_t)mem;R(ch+4)=N;
    R(ch)=CFG|1;R(tim+12)=req;
    a->delay_us(3000);
    if(R(ch+4)!=N){stop(tim,ch);clear(n);return 255;}
    R(tim)=1;
    a->delay_us(8000);
    R(tim)=0;R(tim+12)=0;
    unsigned left=R(ch+4);
    a->delay_us(3000);
    unsigned result=R(ch+4)==left?N-left:255;
    stop(tim,ch);clear(n);
    return result;
}
static int matches(uint32_t tim,unsigned v){
    unsigned hi=0,lo=0,bad=0;
    for(unsigned i=0;i<24000;i++){
        unsigned a=R(tim+0x24)&0xffff;
        unsigned pin=R(GPIO+0x10)&LED;
        unsigned b=R(tim+0x24)&0xffff;
        if(b<a||b-a>4)continue;
        if(a>=20&&b+20<v){if(pin)hi++;else bad++;}
        else if(a>=v+20&&b<980){if(!pin)lo++;else bad++;}
    }
    return hi>10&&lo>10&&bad==0;
}
static unsigned duty(unsigned t){
    if(t>=800)t-=800;else if(t>=400)t-=400;
    if(t>200)t=400-t;
    return (t*t*328u+32768u)>>16;
}
static void level(uint32_t tim,volatile uint32_t *mem,unsigned v){
    mem[0]=v?LED:OFF; /* single aligned store; zero duty is truly off */
    R(tim+0x34)=v<5?5:v;
}
int k6_main(const k6_api_t *a){
    uint32_t ahb=R(RCC+0x14),room=0;
    uint32_t od=R(GPIO+0x14)&LED;
    volatile uint32_t *mem=a->scratch(&room);
    if((R(GPIO)&(3u<<14))!=(1u<<14)||room<N*4||((uintptr_t)mem&3)){
        screen(a,"TIM16/PB7 busy","No changes");a->delay_us(2000000);return -7;
    }
    R(RCC+0x14)=ahb|1u;
    /* No DMA channel ownership assumptions while another transfer is live. */
    for(unsigned n=1;n<=7;n++)if(R(CH(n))&1){
        if(!(ahb&1))R(RCC+0x14)&=~1u;
        screen(a,"DMA busy","No changes");a->delay_us(2000000);return -8;
    }
    unsigned selected=0,tn=0,second=0;
    uint32_t tim=0, enaddr=0, rstaddr=0, bit=0;
    uint32_t saved[4],saved2[4];
    char rows[3][21];
    for(unsigned k=0;k<3;k++){
        tim=k==0?T16:k==1?T15:T3;
        enaddr=RCC+(k==2?0x1c:0x18);
        rstaddr=RCC+(k==2?0x10:0x0c);
        bit=k==0?1u<<17:k==1?1u<<16:1u<<1;
        char *row=rows[k];row[0]='T';row[1]=k==2?'0':'1';row[2]=k==0?'6':k==1?'5':'3';row[3]=':';
        for(unsigned i=4;i<20;i++)row[i]=' ';
        row[20]=0;
        if(R(enaddr)&bit){row[4]='B';tim=0;continue;}
        R(enaddr)|=bit;
        R(rstaddr)|=bit;R(rstaddr)&=~bit;
        unsigned up=0,cmp=0,ix=4;
        for(unsigned n=2;n<=7;n++){
            if(n==5)continue; /* audio channel */
            uint32_t ch=CH(n),save[4];
            row[ix++]='0'+n;
            if(R(DMA)&(15u<<(4u*(n-1u)))){row[ix++]='!';row[ix++]='!';continue;}
            for(unsigned i=0;i<4;i++)save[i]=R(ch+4*i);
            unsigned u=probe(a,tim,n,mem,UDE),c=probe(a,tim,n,mem,CCDE);
            unsigned both=probe(a,tim,n,mem,UDE|CCDE);
            row[ix++]=u==255?'!':u==0?'-':u>=7&&u<=10?'U':'?';
            row[ix++]=c==255?'!':c==0?'-':c>=7&&c<=10?'C':'?';
            if(u>=7&&u<=10)up=n;
            if(c>=7&&c<=10)cmp=n;
            for(unsigned i=1;i<4;i++)R(ch+4*i)=save[i];
            R(ch)=save[0];
            if(u>=7&&u<=10&&c>=7&&c<=10&&both>=14&&both<=20){
                selected=n;second=0;break;
            }
        }
        a->say(row);
        if(!selected&&up&&cmp&&up!=cmp){selected=up;second=cmp;}
        if(selected){
            tn=k;
            for(unsigned i=0;i<4;i++)saved[i]=R(CH(selected)+4*i);
            if(second)for(unsigned i=0;i<4;i++)saved2[i]=R(CH(second)+4*i);
            break;
        }
        R(tim)=0;R(tim+12)=0;R(rstaddr)|=bit;R(rstaddr)&=~bit;
        R(enaddr)&=~bit;tim=0;
    }
    int ret=-9;
    if(selected){
        uint32_t ch=CH(selected);
        R(GPIO+0x18)=OFF;
        timer(tim);clear(selected);
        mem[0]=LED;mem[1]=OFF;
        R(ch+8)=GPIO+0x18;R(ch+12)=(uintptr_t)mem;R(ch+4)=second?1:2;
        R(ch)=(second?CFG&~(1u<<7):CFG)|(1u<<4)|(1u<<5)|1u;
        if(second){
            uint32_t ch2=CH(second);clear(second);
            R(ch2+8)=GPIO+0x18;R(ch2+12)=(uintptr_t)(mem+1);R(ch2+4)=1;
            R(ch2)=(CFG&~(1u<<7))|(1u<<4)|(1u<<5)|1u;
        }
        R(tim+12)=UDE|CCDE;R(tim)=1;
        a->delay_us(10000);
        if(matches(tim,100)){
            level(tim,mem,200);a->delay_us(10000);
            if(matches(tim,200)){
                ret=1;
                screen(a,tn==0?"TIM16 DMA PASS":tn==1?"TIM15 DMA PASS":"TIM3 DMA PASS","20% fixed - 2 sec");
                a->delay_us(2000000); /* no CPU GPIO writes */
                screen(a,"Autonomous PWM","20% breathing x3");
                unsigned released=0;
                for(unsigned t=0;t<1200;t++){
                    if(km_power_switch_off())break;
                    if(!a->key_down())released=1;else if(released)break;
                    level(tim,mem,duty(t));a->delay_us(10000);
                }
            }
        }
        stop(tim,ch);
        if(second){
            uint32_t ch2=CH(second);R(ch2)=0;clear(second);
            for(unsigned i=1;i<4;i++)R(ch2+4*i)=saved2[i];R(ch2)=saved2[0];
        }
        R(GPIO+0x18)=od?LED:OFF;clear(selected);
        for(unsigned i=1;i<4;i++)R(ch+4*i)=saved[i];
        R(ch)=saved[0];
    }
    if(tim){R(tim)=0;R(tim+12)=0;R(rstaddr)|=bit;R(rstaddr)&=~bit;R(enaddr)&=~bit;}
    if(!(ahb&1))R(RCC+0x14)&=~1u;
    if(ret<0){
        if(selected)screen(a,"GPIO phase FAIL","No PWM enabled");
        else{
            a->lcd_text(0,"DMA route FAIL");
            for(unsigned i=0;i<3;i++)a->lcd_text(i+1,rows[i]);
            a->lcd_text(4,"U/C paced ! unpaced");
            a->lcd_text(5,"- none ? wrong rate");
            a->lcd_flush();
        }
        a->delay_us(12000000);
    }
    return ret;
}
