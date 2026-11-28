/* K6T v6-v9 validation for a read-only SPI-backed Designer theme.
 * Portable C variant of the Rust theme_reader::open validation. The reader
 * owns the KUL2 range; no global mutable state or direct SPI access here.
 * Invalid/unavailable data returns 0 without exposing partial metadata.
 * SPDX-License-Identifier: MIT */
#include <stdint.h>
#include <stddef.h>

typedef int (*k6theme_read_t)(void *, uint16_t, uint8_t *, uint16_t);

typedef struct {
    uint8_t kind;
    uint16_t offset, len;
} k6theme_layer_t;

typedef struct {
    uint8_t flags,font,inset,meter,splash;
    uint16_t logo_offset,name_offset;
    uint8_t name_len,marker[8];
    uint16_t meter_offset,battery_offset;
    k6theme_layer_t layers[3];
    uint16_t flat_offset;
    uint8_t separate_names;
    uint16_t font_offset;
} k6theme_result_t;

extern uint32_t k6_crc32(uint32_t crc, const uint8_t *buf, size_t n);

static uint16_t le16(const uint8_t *p) {
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1]<<8));
}
static uint32_t le32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1]<<8) |
           ((uint32_t)p[2]<<16) | ((uint32_t)p[3]<<24);
}
static int take(k6theme_read_t read, void *ctx, uint16_t *at,
                uint16_t end, uint8_t *buf, unsigned n) {
    if (n > (unsigned)(end-*at) || !read(ctx,*at,buf,(uint16_t)n)) return 0;
    *at = (uint16_t)(*at+n);
    return 1;
}
static int layer_len_valid(uint8_t kind, unsigned n) {
    return (kind==0 && n==0) ||
           (kind==1 && n>0 && n<=2048 &&
            (n-(unsigned)(((uint32_t)n*0xAAABu)>>17)*3u)==0) ||
           (kind==2 && n==2048);
}
static int run_valid(uint16_t last, uint16_t pos, uint8_t count) {
    return pos>=last && pos<8192 && count!=0 && count<=128-(pos%128);
}
static int widget_size(uint8_t source,uint8_t font,uint16_t *w,uint16_t *h) {
    *h=8;
    if (font) {
        if (source!=8 && source!=13) return 0;
        if (font==1) {*w=54;*h=10;return 1;}
        if (font==2) {*w=72;*h=12;return 1;}
        return 0;
    }
    switch(source) {
      case 0:case 7:case 12:*w=30;return 1;
      case 1:case 6:case 11:case 29:case 30:case 31:*w=10;return 1;
      case 2:*w=17;return 1;
      case 3:*w=60;return 1;
      case 4:*w=65;return 1;
      case 5:case 10:*w=7;return 1;
      case 8:case 13:*w=82;*h=17;return 1;
      case 9:case 14:*w=12;*h=6;return 1;
      case 15:case 22:case 18:case 25:*w=16;*h=6;return 1;
      case 16:case 23:*w=24;*h=6;return 1;
      case 17:case 24:case 19:case 26:*w=4;*h=6;return 1;
      case 20:case 27:*w=20;*h=6;return 1;
      case 21:case 28:*w=32;*h=6;return 1;
      case 32:case 33:*w=60;return 1;
      default:return 0;
    }
}

/* The public result is valid only on 1; callers must not inspect it on 0.
 * Read callbacks are bounded by the caller's validated KUL2 object length. */
int k6theme_open(k6theme_read_t read,void *ctx,k6theme_result_t *out) {
    uint8_t header[12],meta[14],buf[48];
    uint16_t at,end;
    uint32_t expected,crc=0;
    unsigned i,j;
    k6theme_result_t t={0};
    if(!read || !out || !read(ctx,0,header,12) ||
       header[0]!='K'||header[1]!='6'||header[2]!='T' ||
       header[3]<6||header[3]>9||header[6]!=1||header[7]!=0) return 0;
    {uint32_t declared=12u+(uint32_t)le16(header+4);
     if(declared<35||declared>8192) return 0;
     end=(uint16_t)declared;}
    expected=le32(header+8);
    at=12;
    while(at<end) {
        unsigned n=(end-at)<48 ? (end-at) : 48;
        if(!take(read,ctx,&at,end,buf,n))return 0;
        crc=k6_crc32(crc,buf,n);
    }
    if(crc!=expected)return 0;
    at=12;
    if(!take(read,ctx,&at,end,meta,14))return 0;
    if(meta[0]>3 || meta[1]>1 || meta[2]>3 || meta[3]>3 ||
       meta[4]>(header[3]>=7?3:2) || meta[5]>1) return 0;
    for(i=6;i<14;i++)if(meta[i]&1)return 0;
    t.flags=meta[0];t.font=meta[1];t.inset=meta[2];
    t.meter=meta[3];t.splash=meta[4];
    t.separate_names=(uint8_t)(header[3]==9);
    for(i=0;i<8;i++)t.marker[i]=meta[6+i];
    if(t.meter==3) {
        unsigned left=0,right=0;
        t.meter_offset=at;
        if(!take(read,ctx,&at,end,buf,14))return 0;
        for(i=0;i<14;i++) {
            if(buf[i]&7)return 0;
            if(buf[i]) {if(i<7)left=1;else right=1;}
        }
        if(!left||!right)return 0;
    }
    if(meta[5]) {
        t.battery_offset=at;
        for(i=0;i<5;i++) {
            unsigned ink=0;
            if(!take(read,ctx,&at,end,buf,24))return 0;
            for(j=0;j<24;j++)if(buf[j])ink=1;
            if(!ink)return 0;
            for(j=2;j<24;j+=3)if(buf[j]&127)return 0;
        }
    }
    if(t.splash==3) {
        unsigned ink=0;
        t.logo_offset=at;
        if(!take(read,ctx,&at,end,buf,32))return 0;
        for(i=0;i<32;i++)if(buf[i])ink=1;
        if(!ink)return 0;
    }
    if(header[3]>=8) {
        uint8_t n;
        unsigned nonblank=0;
        if(!take(read,ctx,&at,end,buf,1))return 0;
        n=buf[0];
        if(n>14 || (n==0&&header[3]==8))return 0;
        t.name_offset=at;t.name_len=n;
        if(!take(read,ctx,&at,end,buf,n))return 0;
        for(i=0;i<n;i++) {
            uint8_t b=buf[i];
            if((b>='0'&&b<='9')||(b>='A'&&b<='Z')||
               (b>='a'&&b<='z')) nonblank=1;
            else if(b!=' '&&b!='_'&&b!='-') return 0;
        }
        if(n && !nonblank)return 0;
    }
    for(i=0;i<3;i++) {
        uint8_t kind;
        unsigned length;
        uint16_t stop,last=0;
        int ink=0,marker=0;
        if(!take(read,ctx,&at,end,buf,3))return 0;
        kind=buf[0];length=le16(buf+1);
        if(!layer_len_valid(kind,length) || length>(unsigned)(end-at))return 0;
        stop=(uint16_t)(at+length);
        t.layers[i].kind=kind;
        t.layers[i].len=(uint16_t)length;
        t.layers[i].offset=at;
        while(at<stop) {
            unsigned n=(stop-at)<48?(stop-at):48;
            if(!take(read,ctx,&at,stop,buf,n))return 0;
            if(kind==1) {
                for(j=0;j<n;j+=3) {
                    uint16_t w=(uint16_t)((buf[j]<<8)|buf[j+1]);
                    uint16_t pos=(uint16_t)(w&0x7fffu);
                    uint8_t count=buf[j+2];
                    if(!run_valid(last,pos,count))return 0;
                    last=(uint16_t)(pos+count);
                    if(!(w&0x8000u))ink=1;
                }
            } else {
                for(j=0;j<n;j++) {
                    uint8_t b=buf[j];
                    if((b&(b>>1)&0x55u)!=0)return 0;
                    if(b&0x55u)ink=1;
                }
            }
        }
        for(j=0;j<8;j++)if(t.marker[j])marker=1;
        if(i && ((kind!=0&&!ink)||(!t.flags&&!marker&&!ink)))return 0;
    }
    if(!take(read,ctx,&at,end,buf,1))return 0;
    if(buf[0]>1)return 0;
    if(buf[0]) {
        t.font_offset=at;
        for(i=0;i<11;i++) {
            int ink=0;
            if(!take(read,ctx,&at,end,buf,12))return 0;
            for(j=0;j<12;j++)if(buf[j])ink=1;
            if(!ink)return 0;
        }
    }
    t.flat_offset=at;
    {
        uint32_t seen[2]={0,0};
        unsigned count=t.separate_names?34:32;
        for(i=0;i<count;i++) {
            uint16_t width,height;
            uint8_t source;
            unsigned bank;
            uint32_t bit;
            if(!take(read,ctx,&at,end,buf,5))return 0;
            source=buf[0];
            if(!widget_size(source,buf[3],&width,&height))return 0;
            if(buf[3]==2 && !t.font_offset)return 0;
            if(source>count)return 0;
            bank=source>>5;
            bit=(uint32_t)1u<<(source&31);
            if((seen[bank]&bit)||buf[4]>1 ||
               (unsigned)buf[1]+width>128||(unsigned)buf[2]+height>64)return 0;
            seen[bank]|=bit;
        }
    }
    if(at!=end)return 0;
    *out=t;
    return 1;
}
