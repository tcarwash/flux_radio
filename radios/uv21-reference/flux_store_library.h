/* Read-only persistent module library. Called from the arena-owning
 * session, never from ISR or while SURF still owns its arena. MIT */
#ifndef FLUX_STORE_LIBRARY_H
#define FLUX_STORE_LIBRARY_H
#include "../../../c/k6/user_store.h"
#include "flux_uv21_storage_layout.h"
_Static_assert(KU_BASE==FLUX_UV21_USER_BASE,"KUL2 partition mismatch");
_Static_assert(sizeof(ku_dir_t)<ARENA_BYTES,"directory scratch fits");
static int fs_read(uint32_t a,void *p,uint32_t n){
    if(!flux_uv21_store_contains(a,n))return -1;
    /* Bounded chunks and power-switch checks; never expose write opcodes. */
    for(unsigned i=0;i<n;){
        unsigned k=n-i;if(k>256)k=256;
        surf_check_power_off();nor_read(a+i,(uint8_t*)p+i,k);i+=k;
    }
    return 0;
}
static int fs_deny_program(uint32_t a,const void*p,uint32_t n){
    (void)a;(void)p;(void)n;return -1;
}
static int fs_deny_erase(uint32_t a){(void)a;return -1;}
static const kl_flash_t fs_flash={fs_read,fs_deny_program,fs_deny_erase};
int nor_erase_4k(uint32_t addr);
int nor_prog_page(uint32_t addr,const uint8_t *buf,uint32_t n);
static int fs_write_program(uint32_t a,const void *p,uint32_t n){
    if(!flux_uv21_store_contains(a,n))return -1;
    const uint8_t *src=(const uint8_t*)p;
    for(uint32_t off=0;off<n;){
        uint32_t page_rem=256u-((a+off)&0xFFu);
        uint32_t chunk=n-off;
        if(chunk>page_rem)chunk=page_rem;
        surf_check_power_off();
        if(nor_prog_page(a+off,src+off,chunk))return -1;
        off+=chunk;
    }
    return 0;
}
static int fs_write_erase(uint32_t a){
    if(!flux_uv21_store_contains(a,KL_SECTOR)||(a&(KL_SECTOR-1u)))return -1;
    surf_check_power_off();
    return nor_erase_4k(a);
}
static const kl_flash_t fs_write_flash={fs_read,fs_write_program,fs_write_erase};
#include "flux_panel.h"
/* Foreground inspection only: plausible module headers, not proof of
 * authentication. Scratch stays below the UART line at the arena tail. */
int flux_uv21_catalog_ids(const uint8_t **ids,const char **names) {
    ku_dir_t *d=(ku_dir_t*)arena;
    uint8_t *list=arena+sizeof(*d);
    char *labels=(char *)(list+KU_SECTORS);
    _Static_assert(FLUX_CATALOG_NAME==KL_NAME,"shared name width");
    _Static_assert(sizeof(ku_dir_t)+KU_SECTORS*(1u+KL_NAME)<ARENA_BYTES-UM_LINE_MAX,
                   "catalog scratch must not overlap UART line");
    *ids=list;*names=labels;
    if(ku_open(d,&fs_flash))return -1;
    unsigned count=0;
    for(unsigned id=0;id<KU_IDS;id++){
        uint32_t addr;unsigned n;uint8_t h[16];
        if(ku_lookup(d,id,&addr,&n)||n<26||n>ARENA_BYTES-RAM_MIN||
           fs_read(addr,h,sizeof h))continue;
        unsigned code=h[4]|((unsigned)h[5]<<8);
        unsigned entry=h[6]|((unsigned)h[7]<<8);
        if(h[0]!='U'||h[1]!='2'||h[2]!='M'||h[3]!=MC_ABI||
           !h[12]||h[12]>UM_LEVEL||h[13]!=1||h[14]||h[15]!=id||
           code+24!=n||entry>=code||(entry&1))continue;
        if(count==KU_SECTORS)return -1;
        char *name=labels+count*KL_NAME;
        for(unsigned j=0;j<KL_NAME;j++)name[j]=0;
        /* Existing K6NM prefix; inspect only wholly within code, not tag.
         * Names are advisory until the normal loader verifies the image. */
        uint8_t block[4+KL_NAME];
        if(code>=sizeof block && entry>=sizeof block &&
           !fs_read(addr+HDR,block,sizeof block) &&
           block[0]=='K' && block[1]=='6' && block[2]=='N' && block[3]=='M'){
            unsigned j=0;
            for(;j<KL_NAME && block[4+j];j++){
                unsigned c=block[4+j];
                if(!((c>='A'&&c<='Z')||(c>='0'&&c<='9')||c==' '||
                     c=='-'||c=='/'||c=='.'))break;
                name[j]=(char)c;
            }
            if(j<KL_NAME && block[4+j])name[0]=0;
        }
        list[count++]=(uint8_t)id;
    }
    return (int)count;
}
#include "flux_panel.h"
int flux_uv21_object_find(flux_uv21_object_t *object,const char magic[4]){
    ku_dir_t *d=(ku_dir_t*)arena;
    object->addr=object->len=0;
    if(ku_open(d,&fs_flash))return -1;
    for(unsigned id=0;id<KU_IDS;id++){
        uint32_t a;unsigned n;uint8_t h[4];
        if(ku_lookup(d,id,&a,&n)||n<4||fs_read(a,h,4))continue;
        if(h[0]==(uint8_t)magic[0]&&h[1]==(uint8_t)magic[1]&&
           h[2]==(uint8_t)magic[2]&&h[3]==(uint8_t)magic[3]){
            object->addr=a;object->len=n;return 1;
        }
    }
    return 0;
}
int flux_uv21_object_read(void *ctx,uint32_t off,void *out,unsigned n){
    const flux_uv21_object_t *o=ctx;
    if(!o||off>o->len||n>o->len-off||
       !flux_uv21_store_contains(o->addr,o->len))return -1;
    return fs_read(o->addr+off,out,n);
}
/* Read-only Designer browser: skip corrupt/unsupported objects instead
 * of letting a low-ID damaged palette shadow all later valid palettes. */
unsigned flux_uv21_asset_next(unsigned id,int direction,unsigned size,
    int (*decode)(void *,const uint8_t *,unsigned),void *out){
    _Static_assert(sizeof(ku_dir_t)<=FLUX_UV21_BAND_SCRATCH_OFFSET,
                   "asset directory must not overwrite band-scan scratch");
    uint8_t b[44];
    if(size>sizeof b||!decode||!out)return KU_IDS;
    ku_dir_t *d=(ku_dir_t*)arena;
    if(ku_open(d,&fs_flash))return KU_IDS;
    for(unsigned i=0;i<KU_IDS;i++){
        if(id>=KU_IDS)id=direction<0?KU_IDS-1:0;
        else if(direction<0)id=id? id-1:KU_IDS-1;
        else if(++id==KU_IDS)id=0;
        uint32_t a;unsigned n;
        if(ku_lookup(d,id,&a,&n)|| (size?n!=size:
           (n!=FLUX_PALETTE_ASSET_BYTES&&n!=FLUX_LAYOUT_ASSET_BYTES))||fs_read(a,b,n))continue;
        if(decode(out,b,n))return id;
    }
    return KU_IDS;
}
unsigned flux_uv21_history_load(flux_smart_scan_t *s,const flux_scan_key_t *keys,unsigned count){
    ku_dir_t *d=(ku_dir_t*)arena;
    uint8_t *b=arena+sizeof(*d);
    _Static_assert(sizeof(ku_dir_t)+FLUX_HISTORY_MAX_BYTES<=FLUX_UV21_BAND_SCRATCH_OFFSET,
                   "history reader must not overwrite band-scan keys");
    unsigned bytes=flux_history_bytes(count);
    if(!bytes||ku_open(d,&fs_flash))return KU_IDS;
    for(unsigned id=0;id<KU_IDS;id++){
        uint32_t addr;unsigned n;
        if(ku_lookup(d,id,&addr,&n)||n!=bytes||fs_read(addr,b,n))continue;
        if(flux_history_decode(s,keys,count,b,n))return id;
    }
    return KU_IDS;
}
static int palette_decode(void *out,const uint8_t *b,unsigned n){
    return flux_theme_design_decode(out,b,n);
}
unsigned flux_uv21_palette_next(unsigned id,int direction,flux_theme_design_t *design){
    return flux_uv21_asset_next(id,direction,0,
                                palette_decode,design);
}
enum {FS_LIST=1,FS_RUN=2,FS_FORMAT=3,FS_REMOVE=4};
static unsigned pending_id;
static uint8_t keypad_request, keypad_result;
int flux_uv21_catalog_request(unsigned id){
    if(id>=KU_IDS || umod_pending())return 0;
    pending_id=id;pending_fs=FS_RUN;keypad_request=1;
    return 1;
}
int flux_uv21_catalog_requested(void){return keypad_request;}
int flux_uv21_catalog_result(void){return keypad_result;}
/* Status/CRC commands remain in flux_storage_uart.h. */
static void fs_error(const char *why){
    con_puts("fs bad ");con_puts(why);con_nl();
}
static __attribute__((noinline)) int fs_handle_put(const uint8_t *line){
    uint32_t id,want_crc;
    if(!num(line+7,2,&id)||id>=KU_IDS){fs_error("id");return CONT;}
    if(!num(line+10,8,&want_crc)){fs_error("crc");return CONT;}
    if(!up_want||up_got!=up_want||up_want>ARENA_BYTES-sizeof(ku_dir_t)){
        fs_error("length");return LEAVE;
    }
    if(crc32(arena,up_want)!=want_crc){fs_error("crc");return LEAVE;}
    ku_dir_t *d=(ku_dir_t *)(arena+ARENA_BYTES-sizeof(ku_dir_t));
    if(ku_open(d,&fs_write_flash)){fs_error("directory");return LEAVE;}
    if(ku_put(d,&fs_write_flash,id,arena,up_want)){fs_error("write");return LEAVE;}
    con_puts("fs ok put");con_kv_hex("id",id,2);con_kv_dec("len",up_want);con_nl();
    return LEAVE;
}
static int fs_library_request(const uint8_t *line,uint32_t n,int idle){
    if(n==7&&line[0]=='f'&&line[1]=='s'&&line[2]==' '&&
       line[3]=='l'&&line[4]=='i'&&line[5]=='s'&&line[6]=='t'){
        if(!idle){con_puts("fs bad busy");con_nl();return CONT;}
        pending_fs=FS_LIST;return LEAVE;
    }
    if(n==12&&line[0]=='f'&&line[1]=='s'&&line[2]==' '&&
       line[3]=='r'&&line[4]=='e'&&line[5]=='m'&&line[6]=='o'&&
       line[7]=='v'&&line[8]=='e'&&line[9]==' '){
        uint32_t id;
        if(!idle){con_puts("fs bad busy");con_nl();return CONT;}
        if(!num(line+10,2,&id)||id>=KU_IDS){con_puts("fs bad id");con_nl();return CONT;}
        pending_fs=FS_REMOVE;pending_id=id;return LEAVE;
    }
    if(n==9&&line[0]=='f'&&line[1]=='s'&&line[2]==' '&&
       line[3]=='f'&&line[4]=='o'&&line[5]=='r'&&line[6]=='m'&&
       line[7]=='a'&&line[8]=='t'){
        if(!idle){con_puts("fs bad busy");con_nl();return CONT;}
        pending_fs=FS_FORMAT;return LEAVE;
    }
    if(n==18&&line[0]=='f'&&line[1]=='s'&&line[2]==' '&&
       line[3]=='p'&&line[4]=='u'&&line[5]=='t'&&line[6]==' '&&
       line[9]==' '){
        if(idle){fs_error("session");return CONT;}
        return fs_handle_put(line);
    }
    if(n==12&&line[0]=='f'&&line[1]=='s'&&line[2]==' '&&
       line[3]=='r'&&line[4]=='e'&&line[5]=='m'&&line[6]=='o'&&
       line[7]=='v'&&line[8]=='e'&&line[9]==' '){
        uint32_t id;
        if(!idle){con_puts("fs bad busy");con_nl();return CONT;}
        if(!num(line+10,2,&id)||id>=KU_IDS){con_puts("fs bad id");con_nl();return CONT;}
        pending_fs=FS_REMOVE;pending_id=id;return LEAVE;
    }
    if(n==9&&line[0]=='f'&&line[1]=='s'&&line[2]==' '&&
       line[3]=='r'&&line[4]=='u'&&line[5]=='n'&&line[6]==' '){
        uint32_t id;
        if(!idle){con_puts("fs bad busy");con_nl();return CONT;}
        if(!num(line+7,2,&id)||id>=KU_IDS){con_puts("fs bad id");con_nl();return CONT;}
        pending_fs=FS_RUN;pending_id=id;return LEAVE;
    }
    return -1;
}
static void fs_library_session(const um_api_t *api){
    unsigned op=pending_fs,id=pending_id;pending_fs=0;line_n=0;
    keypad_request=0;keypad_result=0;
    /* This scratch is overwritten by a loaded image only after lookup. */
    ku_dir_t *d=(ku_dir_t*)arena;
    if(op==FS_FORMAT){
        if(ku_format(d,&fs_write_flash)){fs_error("format");return;}
        con_puts("fs ok format");con_nl();return;
    }
    if(op==FS_REMOVE){
        if(ku_open(d,&fs_write_flash)){fs_error("directory");return;}
        if(ku_remove(d,&fs_write_flash,id)){fs_error("remove");return;}
        con_puts("fs ok remove");con_kv_hex("id",id,2);con_nl();return;
    }
    if(ku_open(d,&fs_flash)){fs_error("directory");return;}
    if(op==FS_LIST){
        unsigned count=0;
        for(unsigned i=0;i<KU_IDS;i++){
            uint32_t a;unsigned n;
            if(ku_lookup(d,i,&a,&n))continue;
            uint8_t h[16];
            const char *kind="opaque";
            if(n>=sizeof h&&!fs_read(a,h,sizeof h)){
                if(h[0]=='U'&&h[1]=='2'&&h[2]=='M'&&h[13]==1&&h[15]==i)kind="module";
                else if(h[0]=='K'&&h[1]=='6'&&h[2]=='T')kind="theme";
            }
            con_puts("fs object");con_kv_hex("id",i,2);con_kv_dec("len",n);
            con_puts(" kind=");con_puts(kind);con_nl();count++;
        }
        con_puts("fs list");con_kv_dec("count",count);con_nl();return;
    }
    uint32_t a;unsigned n;
    if(ku_lookup(d,id,&a,&n)){fs_error("empty");return;}
    if(n<HDR+TAG+2||n>ARENA_BYTES-RAM_MIN){fs_error("length");return;}
    if(fs_read(a,arena,n)){fs_error("read");return;}
    if(mc_check_library(arena,n,MAGIC,UM_LEVEL,id)!=MC_READY){fs_error("auth");return;}
    unsigned entry=HDR+le16(arena+6);
    con_puts("fs run");con_kv_hex("id",id,2);con_nl();
    run_image(api,0,n,entry);
    keypad_result=1;
}
#endif
