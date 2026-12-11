"""Native and Cortex-M0 execution of the same Designer reader/metadata bridge."""
import ctypes as C
import shutil
import struct
import subprocess
import sys
from pathlib import Path
import pytest
import unicorn as u
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from k6_theme_page_probe import build,budget,SOURCE
from k6_theme_package import pack
ORIGIN=0x20002000;HOST=0x08002000;STOP=0x08001000;BLOB=0x60000000;OUT=0x20005000

@pytest.fixture(scope='module',params=[False,True],ids=['multi-version','v9-only'])
def probe(tmp_path_factory,request):
    v9_only=request.param
    if not shutil.which('rustc'):pytest.skip('Rust compiler unavailable')
    d=tmp_path_factory.mktemp('theme-page-probe');lib=d/'theme.so'
    subprocess.run(['rustc','--edition=2021',*(['--cfg','k6_theme_v9_only'] if v9_only else []),'--crate-type','cdylib','-O',str(SOURCE),'-o',str(lib)],check=True)
    native=C.CDLL(str(lib));cb=C.CFUNCTYPE(C.c_bool,C.c_void_p,C.c_uint16,C.c_void_p,C.c_size_t);native.theme_page_open.argtypes=[cb,C.c_void_p,C.c_void_p];native.theme_page_open.restype=C.c_int32
    src=d/'host.c';src.write_text('''#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
static bool read(void *ctx,uint16_t off,uint8_t *dst,size_t n){
 unsigned len=(uintptr_t)ctx;if(n>48||off>len||n>len-off)return false;
 for(unsigned i=0;i<n;i++)dst[i]=((volatile uint8_t*)0x60000000)[off+i];return true;
}
int run(unsigned len,unsigned entry,uint8_t *out){
 return ((int(*)(void*,void*,void*))entry)((void*)read,(void*)len,out);
}
''');o=d/'host.o';elf=d/'host.elf';b=d/'host.bin'
    subprocess.run(['clang','--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb','-Oz','-ffreestanding','-fno-builtin','-ffunction-sections','-c',str(src),'-o',str(o)],check=True)
    subprocess.run(['ld.lld','--gc-sections',f'-Ttext={HOST:#x}','-e','run','-o',str(elf),str(o)],check=True);subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(b)],check=True)
    entry=int(next(l.split()[0] for l in subprocess.check_output(['llvm-nm',str(elf)],text=True).splitlines() if l.endswith(' T run')),16)
    page=build(ORIGIN,v9_only=v9_only);magic,org,fn=struct.unpack_from('<III',page);assert magic==0x0117504b and org==ORIGIN and fn&1
    return native,cb,b.read_bytes(),entry,page,fn,v9_only


def test_parser_page_native_arm_parity(probe):
    native,cb,host,entry,page,fn,v9_only=probe
    m=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB|u.UC_MODE_MCLASS);m.mem_map(0x08000000,0x20000);m.mem_write(HOST,host);m.mem_map(0x20000000,0x8000);m.mem_write(ORIGIN,page);m.mem_map(BLOB,0x4000)
    good=[pack(x,v9_only=v9_only) for x in ('flux','classic','minimal')]
    bad=[b'',good[0][:25],good[0][:-1],b'bad!'+good[0][4:],good[0][:-1]+bytes([good[0][-1]^1])]
    if v9_only:bad += [pack("flux"),pack("flux",name="Legacy") ]
    for blob in good+bad:
        @cb
        def read(_,off,dst,n):
            if n>48 or off+n>len(blob):return False
            C.memmove(dst,blob[off:off+n],n);return True
        out=C.create_string_buffer(b'\xa5'*48,48);nr=native.theme_page_open(read,None,out)
        m.mem_write(BLOB,b'\0'*0x4000);m.mem_write(BLOB,blob);m.mem_write(OUT-16,b'\x5a'*16+b'\xa5'*48+b'\x3c'*16)
        for r,v in [(UC_ARM_REG_R0,len(blob)),(UC_ARM_REG_R1,fn),(UC_ARM_REG_R2,OUT),(UC_ARM_REG_SP,0x20007ff0),(UC_ARM_REG_LR,STOP|1)]:m.reg_write(r,v)
        m.emu_start(entry|1,STOP,count=5000000);assert m.reg_read(UC_ARM_REG_PC)==STOP
        ar=struct.unpack('<i',struct.pack('<I',m.reg_read(UC_ARM_REG_R0)))[0]
        assert ar==nr and bytes(m.mem_read(OUT,48))==out.raw
        assert bytes(m.mem_read(OUT-16,16))==b'\x5a'*16 and bytes(m.mem_read(OUT+48,16))==b'\x3c'*16
        if blob in good:assert nr==0 and out.raw[0]<=3 and (not v9_only or out.raw[6]==1)
        else:assert nr==-1 and out.raw==b'\xa5'*48
    b=budget(len(page));assert b['spare_with_guard']<0 and b['system_envelope_bytes']<4096
