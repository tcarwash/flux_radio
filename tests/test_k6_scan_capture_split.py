"""Run actual capture wrapper on Cortex-M0 with stubbed snapshot and RF transport."""
import struct
import subprocess
from pathlib import Path
import pytest
import unicorn as u
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC

ROOT=Path(__file__).resolve().parents[1];K=ROOT/'c/k6'
FLASH=0x08002000;STOP=0x08001000;STATE=0x20000000;FRAME=0x20001000
AHB=0x40021014;APB=0x40021018;DMA=0x40020000;GPIO=0x48000400;POWER=0x48000010

@pytest.fixture(scope='module')
def capture(tmp_path_factory):
    d=tmp_path_factory.mktemp('scan-capture');src=d/'host.c'
    src.write_text('''#include "if_scan.h"
#define W(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define S 0x20000000u
static uint16_t read(uint8_t r){return (uint16_t)W(S+4*r);}
static int write(uint8_t r,uint16_t v){
 if(W(S)==3 && r==0x73 && v==0x20){W(S+4)=1;return -1;}
 W(S+4*r)=v;return 0;
}
static void delay(uint32_t us){(void)us;}
static const k6_api_t api={.fd_read=read,.fd_write=write,.delay_us=delay};
int k6_if_snapshot_capture(k6_if_snapshot_t *s,unsigned ratio,uint32_t step,uint32_t *rate){
 (void)ratio;(void)step;W(S+8)=1;
 s->fft[0].i=1234;s->fft[0].q=-567;*rate=11000;
 W(0x40020008u)=W(S)==1?1:0;return W(S)==2?-1:0;
}
int run(unsigned mode){W(S)=mode;return k6_if_scan_capture(&api,(void*)0x20001000u,8);}
''')
    flags=['--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb','-Oz','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections','-I'+str(K)]
    objs=[]
    for i,s in enumerate([src,K/'if_scan.c']):
        o=d/f'{i}.o';objs.append(str(o));subprocess.run(['clang',*flags,'-c',str(s),'-o',str(o)],check=True)
    elf=d/'host.elf';binary=d/'host.bin'
    subprocess.run(['ld.lld','--gc-sections',f'-Ttext={FLASH:#x}','-e','run','-o',str(elf),*objs],check=True)
    subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(binary)],check=True)
    entry=int(next(l.split()[0] for l in subprocess.check_output(['llvm-nm',str(elf)],text=True).splitlines() if l.endswith(' T run')),16)
    return binary.read_bytes(),entry


def run(capture,mode,*,ahb=0x10,apb=0x400,dma=0,gpio=0,power=0):
    m=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB|u.UC_MODE_MCLASS)
    for addr,size in [(0x08000000,0x20000),(STATE,0x8000),(DMA,0x2000),(0x48000000,0x1000)]:m.mem_map(addr,size)
    m.mem_write(FLASH,capture[0]);m.mem_write(FRAME,b'\x55'*2692)
    def put(a,v):m.mem_write(a,struct.pack('<I',v))
    def get(a):return struct.unpack('<I',m.mem_read(a,4))[0]
    for a,v in [(AHB,ahb),(APB,apb),(DMA+8,dma),(GPIO,gpio),(POWER,power),(STATE+0x33*4,0x112),(STATE+0x34*4,0x1234),(STATE+0x73*4,0x20)]:put(a,v)
    m.reg_write(UC_ARM_REG_R0,mode);m.reg_write(UC_ARM_REG_SP,STATE+0x7ff0);m.reg_write(UC_ARM_REG_LR,STOP|1)
    m.emu_start(capture[1]|1,STOP,count=100000);assert m.reg_read(UC_ARM_REG_PC)==STOP
    rc=struct.unpack('<i',struct.pack('<I',m.reg_read(UC_ARM_REG_R0)))[0]
    assert get(AHB)==ahb and get(APB)==apb
    assert get(STATE+0x33*4)==0x112 and get(STATE+0x34*4)==0x1234
    if mode!=3:assert get(STATE+0x73*4)==0x20
    return rc,get(STATE+8),get(STATE+4),bytes(m.mem_read(FRAME+2048,644))


@pytest.mark.parametrize('mode,expected',[(0,0),(1,-7),(2,-1),(3,-9)])
def test_capture_result_and_restore(capture,mode,expected):
    rc,called,restore_failed,data=run(capture,mode)
    assert rc==expected and called==1 and restore_failed==(mode==3)
    assert data[:4]==struct.pack('<hh',1234,-567)
    assert data[512:516]==struct.pack('<I',11000)
    assert data[516:]==b'\x55'*128 # capture must not run FFT

@pytest.mark.parametrize('kw,expected',[({'apb':1<<18},-7),({'dma':1},-7),({'gpio':4},-4),({'power':1<<15},-2)])
def test_refuse_before_capture(capture,kw,expected):
    rc,called,_,data=run(capture,0,**kw)
    assert rc==expected and called==0 and data==b'\x55'*644
