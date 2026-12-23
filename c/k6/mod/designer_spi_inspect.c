/* Designer theme SPI verifier: a read-only, foreground diagnostics module.
 * Uses the existing API5 fl_read and API6 LCD/keypad. No firmware callback,
 * new module ABI, TX/PTT, SPI program/erase, nor output into resident SRAM.
 * It DOES NOT replace the native Designer renderer yet.
 * SPDX-License-Identifier: MIT */
#define K6_MODULE_LEVEL 6
#define K6_MODULE_OPT z
#include "k6ui.h"
#include "k6_theme_parser.c"

K6_MODULE_NAME("DESIGNER SPI");

/* Freestanding K6 module: no compiler runtime is linked to module images.
 * Implement the two EABI memory primitives used by the portable validator. */
__attribute__((noinline)) void __aeabi_memclr4(void *dst,unsigned n) {
    uint8_t *p=(uint8_t*)dst;
    while(n--)*p++=0;
}
__attribute__((noinline)) void __aeabi_memcpy(void *dst,const void *src,unsigned n) {
    uint8_t *d=(uint8_t*)dst;
    const uint8_t *s=(const uint8_t*)src;
    while(n--)*d++=*s++;
}

#define USER_BASE 0x110000u
#define USER_END  0x190000u
#define DIR_SIZE  1036u

/* Parser's CRC32 is the same incremental IEEE 802.3 CRC used by Rust/KUL2.
 * Local implementation ensures the SPI K6M has no host link dependency. */
uint32_t k6_crc32(uint32_t crc,const uint8_t *p,size_t n) {
    unsigned i,j;
    crc=~crc;
    for(i=0;i<n;i++){
        crc^=p[i];
        for(j=0;j<8;j++)crc=(crc>>1)^(0xEDB88320u & (0u-(crc&1u)));
    }
    return ~crc;
}

typedef struct {
    const k6_api_t *api;
    uint32_t base;
    uint16_t extent;
} theme_slice_t;

static int slice_read(void *v,uint16_t offset,uint8_t *data,uint16_t n) {
    theme_slice_t *s=(theme_slice_t *)v;
    uint32_t addr;
    if(!s||!data||!n||offset>s->extent||n>s->extent-offset)return 0;
    addr=s->base+(uint32_t)offset;
    if(addr<USER_BASE||addr>=USER_END||n>USER_END-addr)return 0;
    return s->api->fl_read(addr,data,n)==0;
}

static uint32_t read32(const uint8_t *b) {
    return (uint32_t)b[0]|((uint32_t)b[1]<<8)|((uint32_t)b[2]<<16)|((uint32_t)b[3]<<24);
}

/* Corruption-safe compact KUL2 directory validation, from libls semantics.
 * Bad/overlapping ranges never become pointers; first valid generation wins.
 */
static int directory(const k6_api_t *api,uint32_t base,uint8_t *d) {
    uint8_t used[126]={0};
    uint32_t crc;
    unsigned i,j;
    if(api->fl_read(base,d,DIR_SIZE)!=0 ||
       read32(d)!=0x324c554bu ||
       read32(d+12)!=~read32(d+4))return 0;
    crc=k6_crc32(0,d+12,DIR_SIZE-12);
    if(crc!=read32(d+8))return 0;
    for(i=0;i<255;i++){
        const uint8_t *e=d+16+4*i;
        unsigned count=e[2]|((unsigned)e[3]<<8);
        unsigned sector=e[0],sectors=e[1];
        if(!count){if(sector||sectors)return 0;continue;}
        if(!sectors||sectors!=(count+4095u)/4096u||
           sector+sectors>126)return 0;
        for(j=sector;j<sector+sectors;j++){
            if(used[j])return 0;
            used[j]=1;
        }
    }
    return 1;
}

static int get_directory(const k6_api_t *api,uint8_t *d,int *packed) {
    uint8_t heads[32];
    uint32_t first=USER_BASE,second=USER_BASE+4096u;
    if(api->fl_read(USER_BASE,heads,16)!=0||
       api->fl_read(USER_BASE+4096u,heads+16,16)!=0)return 0;
    *packed=(read32(heads)==0x324c554bu ||
             read32(heads+16)==0x324c554bu);
    if(!*packed)return 1;
    if(read32(heads+16)==0x324c554bu &&
       (read32(heads)!=0x324c554bu ||
        (int32_t)(read32(heads+20)-read32(heads+4))>0)) {
        first=second;second=USER_BASE;
    }
    if(directory(api,first,d)||directory(api,second,d))return 1;
    return 0;
}

static int open_id(const k6_api_t *api,const uint8_t *d,
                   int packed,unsigned id,theme_slice_t *out) {
    uint32_t base;
    unsigned extent;
    uint8_t h[12];
    if(id>=32)return 0;
    if(packed) {
        const uint8_t *e=d+16+4*id;
        extent=e[2]|((unsigned)e[3]<<8);
        if(extent<35)return 0;
        base=USER_BASE+8192u+4096u*e[0];
    } else {
        base=USER_BASE+id*16384u;
        extent=16384;
    }
    if(base<USER_BASE||base>=USER_END||extent>USER_END-base)return 0;
    if(api->fl_read(base,h,12)!=0 || h[0]!='K'||h[1]!='6'||h[2]!='T'||
       h[3]<6||h[3]>10)return 0;
    if((unsigned)(12u+h[4]+((unsigned)h[5]<<8))>extent)return 0;
    out->api=api;out->base=base;out->extent=(uint16_t)extent;
    return 1;
}

static void display(ui_t *ui,unsigned slot,int rc,
                    const k6theme_result_t *theme,const char *name) {
    char line[UI_COLS+1],*p;
    ui_text(ui,0,"DESIGNER SPI READONLY");
    p=ui_put(line,"SLOT ");p=ui_dec(p,slot,1);
    if(!rc)p=ui_put(p," INVALID");else p=ui_put(p," VALID");
    ui_text(ui,1,line);
    if(rc) {
        p=ui_put(line,"K6T  FONT ");p=ui_dec(p,theme->font,1);
        p=ui_put(p," SPL ");ui_dec(p,theme->splash,1);
        ui_text(ui,2,line);
        p=ui_put(line,"LAYERS ");
        for(unsigned j=0;j<3;j++){*p++=(char)('0'+theme->layers[j].kind);}
        *p=0;ui_text(ui,3,line);
        p=ui_put(line,"NAME ");
        for(unsigned j=0;j<14&&name[j]&&p<line+UI_COLS;j++)*p++=name[j];
        *p=0;ui_text(ui,4,line);
    }else{
        ui_text(ui,2,"NO VALIDATED THEME");
        ui_text(ui,3,"NO BITMAP RENDER");
        ui_text(ui,4,"");
    }
    ui_text(ui,5,"UP/DN SLOT  X EXIT");
    ui_now(ui);
}

int k6_main(const k6_api_t *api) {
    uint8_t d[DIR_SIZE];
    theme_slice_t slice;
    k6theme_result_t theme;
    ui_t ui;
    unsigned id=0;
    int packed=0, ok;
    char name[15];
    if(!api||api->abi!=1||api->level<6)return -3;
    ui_begin(&ui,api,"DESIGNER","SPI PARSER");
    if(!ui.on)return -4;
    ui_release(&ui);
    {uint8_t probe[16];
     if(api->fl_read(USER_BASE,probe,sizeof probe)!=0){
         ui_text(&ui,1,"SPI LIBRARY DENIED");
         ui_now(&ui);
         return -6;
     }}
    if(!get_directory(api,d,&packed)){
        ui_text(&ui,1,"BAD KUL2 DIRECTORY");
        ui_now(&ui);
        return -5;
    }
    for(;;) {
        int key;
        for(unsigned i=0;i<15;i++)name[i]=0;
        ok=open_id(api,d,packed,id,&slice)&&
           k6theme_open(slice_read,&slice,&theme);
        if(ok&&theme.name_len) {
            /* Exact bounded name read from the validated K6T object. */
            if(slice_read(&slice,theme.name_offset,(uint8_t*)name,theme.name_len))
                name[theme.name_len]=0;
        }
        display(&ui,id,ok,&theme,name);
        for(;;){
            key=ui_key(&ui);
            if(key=='X'||km_power_switch_off())return 0;
            if(key=='U'||key=='D'){
                id=(id+(key=='U'?31:1))%32;
                break;
            }
            api->delay_us(10000);
        }
    }
}
