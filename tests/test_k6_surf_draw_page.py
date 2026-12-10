"""Run the actual wide-SURF renderer page and resident renderer on Cortex-M0."""
from pathlib import Path
import struct,subprocess,sys
import pytest
import unicorn as u
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from k6_surf_draw_page import envelope
from k6_system_page_layout import layout,validate_pages
K=ROOT/'c/k6';BASE=0x20001804;STATE=BASE+3520;DST=BASE+7664;OUTPUT=0x20006000;SPI=0x60000000;HOST=0x08002000;STOP=0x08001000;BUILD=b'drawtest'

@pytest.fixture(scope='module')
def renderer(tmp_path_factory):
    d=tmp_path_factory.mktemp('surf-draw');src=d/'host.c';src.write_text(f'''
#define K6_SCAN_DSP_HOST 1
#define K6_MODULE_LEVEL 34
#include "mod/surf.c"
#include "system_page.h"
#define ST ((sf_t*){STATE}u)
#define OUT ((volatile uint8_t*){OUTPUT}u)
#define DST ((uint8_t*){DST}u)
static const uint8_t build[8]={{'d','r','a','w','t','e','s','t'}};
static int read_spi(uint32_t addr,void *buf,uint32_t n){{
 if(addr<KS_BASE||addr>=KS_END||n>KS_END-addr)return -1;
 for(unsigned i=0;i<n;i++)((uint8_t*)buf)[i]=((volatile uint8_t*)0x60000000)[addr-KS_BASE+i];return 0;
}}
static const kl_flash_t fl={{read_spi,0,0}};
static void txt(int line,const char *s){{for(unsigned i=0;i<39;i++){{OUT[line*40+i]=s[i];if(!s[i])break;}}}}
static void wf(const uint8_t *p,int rows,int head){{if(rows==30&&head==0)for(int i=0;i<480;i++)OUT[240+i]=p[i];}}
static void glyph(const uint16_t *p,int n){{if(n==3){{for(int i=0;i<36;i++)OUT[720+i]=((const uint8_t*)p)[i];OUT[757]=((uintptr_t)p>={DST}u && (uintptr_t)p<{DST+3072}u);}}}}
static int flush(void){{OUT[756]++;return 0;}}
static int record(uint32_t addr,void *buf,uint32_t n){{uint8_t *p=buf;
 (void)addr;for(unsigned i=0;i<n;i++)p[i]=0;
 if(n==44){{p[0]=0x40;p[1]=0x4b;p[2]=0x4c;p[6]=0x0b;p[7]=4;p[32]='T';p[33]='E';p[34]='S';p[35]='T';}}
 return 0;
}}
static const k6_api_t api={{.level=34,.lcd_text=txt,.lcd_wf=wf,.lcd_glyphs=glyph,.lcd_flush=flush,.fl_read=record}};
_Static_assert(sizeof(sf_t)+128*sizeof(pm_t)<=2880,"state prefix");
int run(unsigned overlay,unsigned mode){{
 sf_t *s=ST;for(unsigned i=0;i<2880;i++)((volatile uint8_t*)s)[i]=0;
 for(unsigned i=0;i<768;i++)OUT[i]=0;
 s->api=&api;s->bmp=s->bm;s->bd=&BANDS[mode==2?5:2];s->cen=mode==2?118000000u:440600000u;s->ch=25000;s->si=3;s->md=mode==2?2:0;s->gx=3;s->now=1500;s->sel_dbm=-87;s->qfl=40;
 s->pm=(pm_t*)((uint8_t*)s+sizeof(sf_t));s->npm=128;lens(s);
 for(int i=0;i<63;i++)s->lvl[i]=40+(i&15)*3;
 s->pm[0].f=s->cen;s->pm[0].h=120;s->pm[1].f=s->cen+25000;s->pm[1].h=64;
 s->nk=1;s->khz[0]=s->cen;s->kslot[0]=4;
 if(mode==1){{s->wf_view=1;s->wf_count=21;s->wf_next=5;for(unsigned i=0;i<sizeof s->wf;i++)s->wf[i]=(uint8_t)(i*7);}}
 if(mode==3){{s->hold=1;s->audio=1;s->t_msg=2000;s->msg[0]='H';s->msg[1]='I';}}
 if(!overlay)return draw(s);
 int n=ks_load(0,&fl,DST,3072,22,1,build);if(n<0)return n;
 return ((int(*)(sf_t*,const uint16_t*))(*(uint32_t*)(DST+24)))(s,GLYPHS);
}}
''')
    flags=['--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb','-Oz','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections','-DKM_CABLE_ONLY','-I'+str(K),'-I'+str(ROOT/'c')];objs=[]
    for j,s in enumerate([src,K/'system_page.c',K/'k6_mod.c']):
        o=d/f'{j}.o';objs.append(str(o));subprocess.run(['clang',*flags,'-c',str(s),'-o',str(o)],check=True)
    elf=d/'host.elf';binary=d/'host.bin';subprocess.run(['ld.lld','--gc-sections',f'-Ttext={HOST:#x}','-e','run','-o',str(elf),*objs],check=True);subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(binary)],check=True)
    entry=int(next(l.split()[0] for l in subprocess.check_output(['llvm-nm',str(elf)],text=True).splitlines() if l.endswith(' T run')),16)
    page=envelope(BASE,BUILD);assert validate_pages([page],BASE,BUILD,require_complete=False,include_draw=True)=={22};return binary.read_bytes(),entry,page


def test_draw_page_exact_parity_and_iq_eviction(renderer):
    code,entry,page=renderer;m=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB|u.UC_MODE_MCLASS)
    m.mem_map(0x08000000,0x20000);m.mem_write(HOST,code);m.mem_map(0x20000000,0x8000);m.mem_map(SPI,0x64000);m.mem_write(SPI,b'\xff'*0x64000)
    m.mem_write(SPI,b'KSD1'+BUILD);m.mem_write(SPI+16+8*22,struct.pack('<II',0x19d000,len(page)));m.mem_write(SPI+4096,page)
    def run(overlay,mode):
        m.mem_write(STATE-16,b'\xa5'*16);m.mem_write(STATE+2880,b'\x5a'*16);m.mem_write(DST+3072,b'\x3c'*16)
        m.reg_write(UC_ARM_REG_R0,overlay);m.reg_write(UC_ARM_REG_R1,mode);m.reg_write(UC_ARM_REG_SP,0x20007ff0);m.reg_write(UC_ARM_REG_LR,STOP|1);m.emu_start(entry|1,STOP,count=2000000)
        assert m.reg_read(UC_ARM_REG_PC)==STOP
        assert bytes(m.mem_read(STATE-16,16))==b'\xa5'*16 and bytes(m.mem_read(STATE+2880,16))==b'\x5a'*16 and bytes(m.mem_read(DST+3072,16))==b'\x3c'*16
        return struct.unpack('<i',struct.pack('<I',m.reg_read(UC_ARM_REG_R0)))[0],bytes(m.mem_read(OUTPUT,768))
    for mode in range(4):
        resident=run(0,mode);assert resident[0]==0 and resident[1][756]==1 and resident[1][757]==0
        m.mem_write(DST,b'\x99'*3072) # close-in IQ has reclaimed the page region
        assert run(1,mode)==resident
    m.mem_write(SPI,b'BAD!');rc,screen=run(1,0);assert rc<0 and not any(screen)


def test_draw_optional_profile_is_complete_and_bounded():
    p=layout(True)[1][22];assert p['offset']+p['capacity']==11776-1040
    assert 3520+2880<=p['offset'] and p['offset']<8044+2048 # overlaps IQ ring only across phases
    with pytest.raises(ValueError):validate_pages([envelope(BASE,BUILD)],BASE,BUILD,require_complete=False)
