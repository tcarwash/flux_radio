"""Execute real post-capture system page in retired DMA RAM, with guarded SPI."""
import ctypes as C
import random
import struct
import subprocess
from pathlib import Path
import pytest
import unicorn as u
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
from modem import k6mod
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from k6_scan_fft_page import envelope,placement,RING_BYTES,FRAME_BYTES
ROOT=Path(__file__).resolve().parents[1]
K=ROOT/'c/k6';ARENA=0x20001804;DST=placement(ARENA,11776);BUILD=b'fft-test'
FLASH=0x08002000;STOP=0x08001000;SPI=0x60000000;BASE=0x19c000

@pytest.fixture(scope='module')
def lab(tmp_path_factory):
    d=tmp_path_factory.mktemp('fft-page')
    (d/'host.c').write_text(f'''#include "system_page.h"
#include "if_scan.h"
#include <stddef.h>
_Static_assert(sizeof(k6_if_scan_frame_t)=={FRAME_BYTES},"frame ABI");
_Static_assert(offsetof(k6_if_scan_frame_t,snapshot.fft)=={RING_BYTES},"DMA boundary");
static const uint8_t build[8]={{'f','f','t','-','t','e','s','t'}};
static int rd(uint32_t a,void *p,uint32_t n){{
 if(a<KS_BASE||a>=KS_END||n>KS_END-a)return -1;
 for(unsigned i=0;i<n;i++)((uint8_t*)p)[i]=((volatile uint8_t*)0x60000000)[a-KS_BASE+i];return 0;
}}
static const kl_flash_t fl={{rd,0,0}};
int run(unsigned stopped,unsigned address){{
 if(stopped!=1||address!={DST}u)return -90; /* model host lease/placement guard */
 k6_if_scan_frame_t *f=(void*)address;
 int n=ks_load(0,&fl,(void*)f->snapshot.ring,sizeof f->snapshot.ring,21,1,build);
 if(n<0)return n;
 ((void(*)(k6_complex16_t*,uint8_t*))(*(uint32_t*)(address+24)))(f->snapshot.fft,f->levels);
 return 0;
}}''')
    flags=['--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb','-Oz','-ffreestanding','-ffunction-sections','-fdata-sections','-DKM_CABLE_ONLY','-I'+str(K),'-I'+str(ROOT/'c')]
    objs=[]
    for i,src in enumerate([d/'host.c',K/'system_page.c',K/'k6_mod.c']):
        obj=d/f'{i}.o';objs.append(str(obj));subprocess.run(['clang',*flags,'-c',str(src),'-o',str(obj)],check=True)
    elf=d/'host.elf';binary=d/'host.bin'
    subprocess.run(['ld.lld','--gc-sections',f'-Ttext={FLASH:#x}','-e','run','-o',str(elf),*objs],check=True)
    subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(binary)],check=True)
    entry=int(next(l.split()[0] for l in subprocess.check_output(['llvm-nm',str(elf)],text=True).splitlines() if l.endswith(' T run')),16)
    so=d/'reference.so';subprocess.run(['cc','-shared','-fPIC','-O2','-DK6_SCAN_LEVELS_ONLY','-I'+str(K),str(K/'if_scan.c'),str(K/'if_spectrum.c'),'-o',str(so)],check=True)
    ref=C.CDLL(str(so)).k6_if_scan_levels;ref.argtypes=[C.c_void_p,C.c_void_p];ref.restype=None
    return binary.read_bytes(),entry,envelope(DST,BUILD),ref


def run(lab,samples,*,bad=None,stopped=1,address=DST):
    host,entry,page,_=lab;page=bytearray(page)
    m=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB|u.UC_MODE_MCLASS)
    m.mem_map(0x08000000,0x20000);m.mem_write(FLASH,host)
    m.mem_map(0x20000000,0x8000);m.mem_map(SPI,0x64000)
    m.mem_write(SPI,b'\xff'*0x64000)
    m.mem_write(DST-16,b'\xa5'*16+b'\x7b'*RING_BYTES+samples+struct.pack('<I',11000)+b'\x55'*128+b'\x5a'*16)
    if bad=='tag':page[40]^=1
    if bad=='build':page=bytearray(envelope(DST,b'wrong-id'))
    if bad=='placement':page=bytearray(envelope(DST+4,BUILD))
    if bad!='missing':
        m.mem_write(SPI,b'KSD1'+BUILD);m.mem_write(SPI+16+8*21,struct.pack('<II',BASE+4096,len(page)));m.mem_write(SPI+4096,bytes(page))
    m.reg_write(UC_ARM_REG_SP,0x20007ff0);m.reg_write(UC_ARM_REG_LR,STOP|1);m.reg_write(UC_ARM_REG_R0,stopped);m.reg_write(UC_ARM_REG_R1,address)
    m.emu_start(entry|1,STOP,count=1500000);assert m.reg_read(UC_ARM_REG_PC)==STOP
    assert bytes(m.mem_read(DST-16,16))==b'\xa5'*16
    assert bytes(m.mem_read(DST+FRAME_BYTES,16))==b'\x5a'*16
    return C.c_int32(m.reg_read(UC_ARM_REG_R0)).value,bytes(m.mem_read(DST+RING_BYTES,644))


def test_fft_page_budget_and_exact_output(lab):
    assert len(lab[2])<=RING_BYTES
    rng=random.Random(721)
    for peak in (0,1,7,100,4096,32767):
        samples=struct.pack('<256h',*(rng.randint(-peak,peak) for _ in range(256)))
        x=C.create_string_buffer(samples,512);levels=C.create_string_buffer(128)
        lab[3](x,levels)
        rc,out=run(lab,samples)
        assert rc==0 and out==x.raw+struct.pack('<I',11000)+levels.raw

@pytest.mark.parametrize('bad',['tag','build','placement','missing'])
def test_refuse_bad_page_preserve_captured_samples(lab,bad):
    samples=b'\x31\x22'*256
    rc,out=run(lab,samples,bad=bad)
    assert rc<0 and out==samples+struct.pack('<I',11000)+b'\x55'*128

@pytest.mark.parametrize('stopped,address',[(0,DST),(1,DST+4)])
def test_reject_nonretired_or_wrong_address(lab,stopped,address):
    samples=b'\x11\x22'*256
    rc,out=run(lab,samples,stopped=stopped,address=address)
    assert rc==-90 and out==samples+struct.pack('<I',11000)+b'\x55'*128
