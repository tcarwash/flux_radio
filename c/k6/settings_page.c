/* SPDX-License-Identifier: MIT
 * Settings presentation, fixed scalar ABI; no hardware access or persistent state. */
#include <stdint.h>
#include "settings_ids.h"
/* Keep Thumb-1 division local to the overlay. Avoid compiler runtime ABI
 * dependencies and signed division by expressing all divisions as unsigned. */
uint32_t __aeabi_uidiv(uint32_t n,uint32_t d){
    if(!d)return 0;
    uint32_t q=0,bit=1;
    while(d<=(n>>1)){d<<=1;bit<<=1;}
    while(bit){if(n>=d){n-=d;q|=bit;}d>>=1;bit>>=1;}
    return q;
}
/* ARM EABI divmod returns quotient in r0, remainder in r1. */
#if defined(__arm__) || defined(__thumb__)
__attribute__((naked)) void __aeabi_uidivmod(void){
    __asm volatile("push {r0,r1,r4,lr}\nbl __aeabi_uidiv\npop {r1,r2,r4}\nmuls r2,r0\nsubs r1,r1,r2\npop {pc}");
}
#endif
#ifndef K6_SETTINGS_EXTENDED_VIEW
#define FLUX_SETTINGS_LEGACY_VIEW
#endif
#include "../common/flux_settings_view.c"
static int render(unsigned id,int32_t v,uint32_t aux,char *out){return flux_settings_format(id,v,aux,out);}
__attribute__((section(".kp_tab"),used)) const uintptr_t kp_tab[]={0x0114504b,(uintptr_t)kp_tab,(uintptr_t)render};
