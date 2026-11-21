/* FD6818B REG_51[14] storage/GP0-status probe -- strictly RX-only.
 *
 * Unlike BK4819v3 (different docs say GPIO0 or GPIO6), the translated
 * FD6818 REV1 register table calls bit14 RESERVED. Writable readback is
 * NOT proof that any input reaches CDCSS, DAC, or the transmitter.
 *
 * Run only on the previously characterized B-chip (ID 4829) with the
 * known RX register baseline: GP0 weak MCU input, RFIC output selector
 * 0, REG_33=9000, REG_51=9037. Both RF PA and RF TX must be off.
 *
 * This module never changes PB1 direction, TIM17, DMA, PA, RX/TX
 * block configuration, frequency, UART, or SPI flash. It temporarily
 * disables GP0 output, probes 0x51 bit14, then restores all changes.
 * SPDX-License-Identifier: MIT
 */
#define K6_MODULE_LEVEL 2
#include "../k6_mod.h"
K6_MODULE_NAME("GP0 SEL");

#define GPIOB 0x48000400u
#define MODER GPIOB
#define PUPDR (GPIOB+0x0cu)
#define IDR (GPIOB+0x10u)
#define PULL_MASK (3u<<2)
#define RCC_AHBENR 0x40021014u
#define RCC_APB2ENR 0x40021018u
#define DMA_CCR1 0x40020008u
#define TIM17EN (1u<<18)
#define GP0_DISABLE 0x0100u
#define SEL_BIT 0x4000u

#ifndef GP0_TEST
static uint32_t rd(uint32_t a){return *(volatile uint32_t*)(uintptr_t)a;}
static void wr(uint32_t a,uint32_t v){*(volatile uint32_t*)(uintptr_t)a=v;}
#define POWER_OFF() km_power_switch_off()
#else
extern uint32_t rd(uint32_t a);
extern void wr(uint32_t a,uint32_t v);
extern int power_off(void);
#define POWER_OFF() power_off()
#endif

static void report(const k6_api_t *api,const char *tag,unsigned a,unsigned b) {
    char buf[60],*p=buf;
    int n;
    while(*tag) *p++=*tag++;
    for(n=12;n>=0;n-=4) *p++="0123456789abcdef"[(a>>n)&15u];
    *p++=' ';
    for(n=12;n>=0;n-=4) *p++="0123456789abcdef"[(b>>n)&15u];
    *p=0;
    api->say(buf);
}
static int safe_rx(const k6_api_t *api){
    uint16_t state=api->fd_read(0x30);
    uint16_t pa=api->fd_read(0x36);
    return ((state&0x400fu)==1u) && pa!=0xffffu && !(pa&0x0080u)
      && !(rd(MODER)&PULL_MASK)
      && !(rd(RCC_APB2ENR)&TIM17EN)
      && (!(rd(RCC_AHBENR)&1u)||!(rd(DMA_CCR1)&1u));
}
static int abort_requested(const k6_api_t *api){
    return api->key_down() || POWER_OFF();
}
int k6_main(const k6_api_t *api){
    uint16_t r33,r34,r51,masked,readback=0,r0a=0,rx60=0;
    uint32_t pulls;
    int ret=-5,disable_attempted=0,sel_attempted=0,pull_changed=0;
    unsigned i,high,matched=0;
    if(api->level<2 || api->fd_read(0x00)!=0x4829u)return -3;
    if(abort_requested(api))return -2;
    if(!safe_rx(api))return -4;
    r33=api->fd_read(0x33);
    r34=api->fd_read(0x34);
    r51=api->fd_read(0x51);
    pulls=rd(PUPDR)&PULL_MASK;
    /* No open-ended writes to unknown chip revisions / altered RX configs. */
    if(r33!=0x9000u || r34!=0u || r51!=0x9037u || pulls!=4u)return -4;
    masked=(uint16_t)(r33|GP0_DISABLE);
    disable_attempted=1;
    /* An error acknowledgment does not guarantee an unchanged register.
       Mark the attempt before writing and restore conservatively even if
       the driver reports failure. */
    if(api->fd_write(0x33,masked) || api->fd_read(0x33)!=masked)goto cleanup;
    if(abort_requested(api)) {ret=-2;goto cleanup;}
    if(!safe_rx(api)) {ret=-4;goto cleanup;}

    /* REG51[14] is RESERVED in the FD6818 guide. One guarded bit,
       no subaudio enable/mode/gain or TX control change. */
    /* Likewise, a partially applied REG_51 write must be restored even
       if it reports an error. The host must not retry uncertain writes. */
    sel_attempted=1;
    if(api->fd_write(0x51,(uint16_t)(r51|SEL_BIT)))goto cleanup;
    readback=api->fd_read(0x51);
    report(api,"gp0sel r51 old,new=",r51,readback);
    if(readback!=(uint16_t)(r51|SEL_BIT)){
        /* A masked bit is useful negative evidence. It is not error-free
           unless the original value is restored and verified. */
        ret=0;goto cleanup;
    }

    /* REG0A must continue following GP0 weak pulls. This is a control
       check only: it cannot validate a transmit modulator path. */
    for(i=0;i<8;i++){
        if(abort_requested(api)){ret=-2;goto cleanup;}
        if(!safe_rx(api) || api->fd_read(0x33)!=masked
           || api->fd_read(0x34)!=r34
           || api->fd_read(0x51)!=(uint16_t)(r51|SEL_BIT)){
            ret=-4;goto cleanup;
        }
        high=i&1u;
        wr(PUPDR,(rd(PUPDR)&~PULL_MASK)|((high?1u:2u)<<2));
        pull_changed=1;
        api->delay_us(2000u);
        if(abort_requested(api)){ret=-2;goto cleanup;}
        if(!safe_rx(api)){ret=-4;goto cleanup;}
        if(((rd(IDR)>>1)&1u)!=high) {ret=-6;goto cleanup;}
        r0a=api->fd_read(0x0a);
        if((r0a&1u)!=high) {ret=-6;goto cleanup;}
        ++matched;
    }
    rx60=api->fd_read(0x60); /* RX subaudio detector (not a TX observable). */
    report(api,"gp0sel matched,rx60=",matched,rx60);
    ret=1; /* Bit latched and REG0A remained responsive, NOT modulator. */
cleanup:
    /* Always restore weak pulls before chip output re-enable and
       always restore selector BEFORE original REG33. */
    if(pull_changed)wr(PUPDR,(rd(PUPDR)&~PULL_MASK)|pulls);
    if(sel_attempted && (api->fd_write(0x51,r51)
                         || api->fd_read(0x51)!=r51))ret=-7;
    if(disable_attempted && (api->fd_write(0x33,r33)
                             || api->fd_read(0x33)!=r33))ret=-7;
    if((rd(PUPDR)&PULL_MASK)!=pulls
       || api->fd_read(0x34)!=r34
       || api->fd_read(0x51)!=r51
       || api->fd_read(0x33)!=r33)ret=-7;
    report(api,"gp0sel restored,result=",r51,(unsigned)(uint16_t)ret);
    return ret;
}
