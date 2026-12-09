/* RAM-only UV-21 Designer RGB565 UART protocol. Does NOT alter U2M,
 * NOR, bootloader, private key, calibration or factory VFO settings.
 *
 * th ?                     report current RAM palette
 * th reset                 discard custom colors; show last built-in
 * th set RRRRGGGG... CCCC  7 x RGB565 big endian, CRC16-XMODEM over 14 bytes.
 *
 * Called from the *existing* umod line parser, including while Flux home
 * owns the LCD. Lines are bounded by the native UM_LINE_MAX (160 bytes).
 * Complete parse/checksum must succeed before changing any colors.
 * SPDX-License-Identifier: MIT */
#ifndef FLUX_THEME_UART_H
#define FLUX_THEME_UART_H
#include <stdint.h>
/* Caller includes the versioned flux_theme.h before this adapter. */

static int flux_th_hex(int c) {
    return c>='0' && c<='9' ? c-'0' :
           c>='a' && c<='f' ? c-'a'+10 :
           c>='A' && c<='F' ? c-'A'+10 : -1;
}
static uint16_t flux_th_crc16(const uint8_t *p,unsigned n) {
    uint16_t crc=0;
    for(unsigned i=0;i<n;i++) {
        crc^=(uint16_t)p[i]<<8;
        for(unsigned bit=0;bit<8;bit++)
            crc=(uint16_t)((crc<<1)^((crc&0x8000u)?0x1021u:0u));
    }
    return crc;
}
static int flux_uv21_theme_handle(const uint8_t *line,uint32_t n) {
    if(!line || n<2 || line[0]!='t' || line[1]!='h')return 0;
    if(n==4 && line[2]==' ' && line[3]=='?') {
        con_puts("th status");
        con_kv_dec("id",flux_theme_current());
        con_kv_dec("custom",flux_theme_custom_active());
        con_nl();
        return 1;
    }
    if(n==8 && line[2]==' ' && line[3]=='r' &&
       line[4]=='e' && line[5]=='s' && line[6]=='e' &&
       line[7]=='t') {
        flux_theme_custom_reset();
        con_puts("th ok reset");con_nl();
        return 1;
    }
    if(n!=40 || line[2]!=' ' || line[3]!='s' ||
       line[4]!='e' || line[5]!='t' || line[6]!=' ' ||
       line[35]!=' ') {
        con_puts("th bad format");con_nl();
        return 1;
    }
    uint8_t bytes[14];
    uint16_t palette[FLUX_THEME_DESIGN_ROLE_COUNT];
    for(unsigned i=0;i<14;i++) {
        int a=flux_th_hex(line[7+i*2]),b=flux_th_hex(line[8+i*2]);
        if(a<0 || b<0) {
            con_puts("th bad hex");con_nl();
            return 1;
        }
        bytes[i]=(uint8_t)((a<<4)|b);
    }
    unsigned expected=0;
    for(unsigned i=36;i<40;i++) {
        int v=flux_th_hex(line[i]);
        if(v<0) {con_puts("th bad crc");con_nl();return 1;}
        expected=(expected<<4)|(unsigned)v;
    }
    if(flux_th_crc16(bytes,14)!=(uint16_t)expected) {
        con_puts("th bad crc");con_nl();
        return 1;
    }
    for(unsigned i=0;i<FLUX_THEME_DESIGN_ROLE_COUNT;i++)
        palette[i]=(uint16_t)(((uint16_t)bytes[2*i]<<8)|bytes[2*i+1]);
    if(!flux_theme_custom_set(palette)) {
        con_puts("th bad palette");con_nl();
        return 1;
    }
    con_puts("th ok custom");con_nl();
    return 1;
}
#endif
