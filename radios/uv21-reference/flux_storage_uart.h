/* Foreground read-only partition evidence. No program/erase callbacks,
 * no loader changes and no arbitrary memory read. SPDX-License-Identifier: MIT */
#ifndef FLUX_STORAGE_UART_H
#define FLUX_STORAGE_UART_H
#include "flux_uv21_storage_layout.h"
#ifndef BUILD_ID
#define BUILD_ID "local"
#endif

/* Share the existing fixed-width hexadecimal parser in umod.c. */
static int num(const uint8_t *t, uint32_t n, uint32_t *v);
static __attribute__((noinline)) int flux_uv21_storage_handle(const uint8_t *line,uint32_t n,int idle){
    if(n<2||line[0]!='f'||line[1]!='s')return 0;
    if(n==4&&line[2]==' '&&line[3]=='?'){
        con_puts("fs status build=" BUILD_ID " base=160000 end=1e0000 readonly=1");
        con_kv_hex("stk",stack_spare(),4);con_nl();return 1;
    }
    if(!idle){con_puts("fs bad busy");con_nl();return 1;}
    uint32_t a;
    if(n!=13||line[2]!=' '||line[3]!='c'||line[4]!='r'||line[5]!='c'||
       line[6]!=' '||!num(line+7,6,&a)||a%4096u||
       !flux_uv21_store_contains(a,4096u)){
        con_puts("fs bad range");con_nl();return 1;
    }
    uint8_t buf[64];uint32_t crc=~0u;unsigned occupied=0;
    for(unsigned off=0;off<4096;off+=sizeof buf){
        surf_check_power_off();
        nor_read(a+off,buf,sizeof buf);
        for(unsigned i=0;i<sizeof buf;i++){
            occupied+=(buf[i]!=0xff);
            crc^=buf[i];
            for(unsigned k=0;k<8;k++)crc=(crc>>1)^(0xedb88320u&-(crc&1u));
        }
    }
    con_puts("fs crc");con_kv_hex("addr",a,6);
    con_kv_hex("crc",~crc,8);con_kv_dec("used",occupied);
    con_kv_hex("stk",stack_spare(),4);con_nl();return 1;
}
#endif
