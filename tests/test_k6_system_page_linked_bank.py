"""Opt-in execution of the actual linked research bank (no hardware access)."""
import os,struct,sys,subprocess
from pathlib import Path
import pytest
import unicorn as u
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from k6_scan_fft_page import arena_layout
from k6_pages import build_id
from k6_system_page_layout import validate_pages,pack_research_bank
HOST=0x08030000;STOP=0x0802fff0;SPI=0x60000000

@pytest.fixture(scope='module')
def bank(tmp_path_factory):
    elf=os.environ.get('K6_LINKED_PAGE_ELF');path=os.environ.get('K6_LINKED_PAGE_BANK')
    if not elf or not path:pytest.skip('set K6_LINKED_PAGE_ELF and K6_LINKED_PAGE_BANK to matching offline research artifacts')
    elf=Path(elf);path=Path(path);base,size=arena_layout(elf);identity=build_id(elf)
    raw=(path/'research-bank.bin').read_bytes()
    draw=(path/'page22.k6s').is_file();theme=(path/'page23.k6s').is_file()
    ids=[18,20,21]+([22] if draw else [])+([23] if theme else [])
    pages=[(path/f'page{i}.k6s').read_bytes() for i in ids]
    validate_pages(pages,base,identity,include_draw=draw,include_theme=theme)
    assert raw==pack_research_bank(pages,base,identity,include_draw=draw,include_theme=theme)
    d=tmp_path_factory.mktemp('actual-bank');k=ROOT/'c/k6';src=d/'host.c';src.write_text('''#include "system_page.h"
static const uint8_t build[8]={'''+','.join(str(x) for x in identity)+'''};
static int read_spi(uint32_t addr,void *buf,uint32_t n){
 if(addr<KS_BASE||addr>=KS_END||n>KS_END-addr)return -1;
 for(unsigned i=0;i<n;i++)((uint8_t*)buf)[i]=((volatile uint8_t*)0x60000000)[addr-KS_BASE+i];return 0;}
static const kl_flash_t fl={read_spi,0,0};
int load(unsigned id,unsigned dst,unsigned functions){return ks_load(0,&fl,(void*)dst,2048,id,functions,build);}
''')
    flags=['--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb','-Oz','-ffreestanding','-ffunction-sections','-fdata-sections','-DKM_CABLE_ONLY','-I'+str(k),'-I'+str(ROOT/'c')];objs=[]
    for j,s in enumerate([src,k/'system_page.c',k/'k6_mod.c']):
        o=d/f'{j}.o';objs.append(str(o));subprocess.run(['clang',*flags,'-c',str(s),'-o',str(o)],check=True)
    h=d/'host.elf';b=d/'host.bin';subprocess.run(['ld.lld','--gc-sections',f'-Ttext={HOST:#x}','-e','load','-o',str(h),*objs],check=True);subprocess.run(['llvm-objcopy','-O','binary',str(h),str(b)],check=True)
    entry=int(next(l.split()[0] for l in subprocess.check_output(['llvm-nm',str(h)],text=True).splitlines() if l.endswith(' T load')),16)
    m=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB|u.UC_MODE_MCLASS);m.mem_map(0x08000000,0x60000);m.mem_map(0x20000000,0x8000);m.mem_map(SPI,0x64000)
    # Map ELF32 little-endian LOAD segments at VMA, including any core division imports.
    data=elf.read_bytes();assert data[:6]==b'\x7fELF\x01\x01';off=struct.unpack_from('<I',data,28)[0];entsize,num=struct.unpack_from('<HH',data,42)
    for i in range(num):
        typ,f,v,p,n,mem,flags,align=struct.unpack_from('<8I',data,off+i*entsize)
        if typ==1 and n:m.mem_write(v,data[f:f+n])
    m.mem_write(HOST,b.read_bytes());m.mem_write(SPI,raw)
    return m,entry,base,size


def call(m,entry,*args):
    for r,a in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3),args):m.reg_write(r,a&0xffffffff)
    m.reg_write(UC_ARM_REG_SP,0x20007ff0);m.reg_write(UC_ARM_REG_LR,STOP|1);m.emu_start(entry|1,STOP,count=2000000)
    assert m.reg_read(UC_ARM_REG_PC)==STOP
    return struct.unpack('<i',struct.pack('<I',m.reg_read(UC_ARM_REG_R0)))[0]


def test_linked_bank_pages(bank):
    m,load,base,size=bank;args=0x20006000;out=args+64;ring=base+8044
    def load_page(id,dst,n):
        assert call(m,load,id,dst,n)>0
        return struct.unpack('<'+'I'*n,m.mem_read(dst+24,4*n))
    # Channel field page, actual CRC-envelope C validator before each call.
    render,scalar=load_page(18,base,2);record=bytearray(39);record[:4]=bytes([0,0,0x35,0x43]);record[38]=1;m.mem_write(args,bytes(record))
    n=call(m,render,args,0,out);assert bytes(m.mem_read(out,n))==b'433.50000'
    assert call(m,scalar,args,5,3,3)==3
    n=call(m,render,args,5,out);assert bytes(m.mem_read(out,n))==b'EL'
    # Page 20 deliberately evicts 18 at same address, no stale pointers called.
    (fmt,)=load_page(20,base,1)
    from k6_settings_page import NAMES
    n=call(m,fmt,NAMES.index('Rit'),-3,0,out);assert bytes(m.mem_read(out,n))==b'-30Hz'
    # Page21 disjoint from the foreground page; all-zero input is all-zero output.
    m.mem_write(ring+2048,b'\0'*512+struct.pack('<I',11000)+b'\x55'*128)
    (fft,)=load_page(21,ring,1);call(m,fft,ring+2048,ring+2564)
    assert bytes(m.mem_read(ring+2048,644))==b'\0'*512+struct.pack('<I',11000)+b'\0'*128
    # Exact-address and expected-count rejection.
    assert call(m,load,21,base,1)<0 and call(m,load,18,base,1)<0

def test_extended_settings_page_actual_bank(bank):
    m,load,base,size=bank
    elf=os.environ['K6_LINKED_PAGE_ELF']
    if not any(l.split()[-1]=='flux_settings_view_v2' for l in subprocess.check_output(['llvm-nm',elf],text=True).splitlines() if l.split()):pytest.skip('legacy scalar page')
    from test_flux_settings_view import CASES
    from k6_settings_page import NAMES
    out=0x20006040
    assert call(m,load,20,base,1)>0
    (fn,)=struct.unpack('<I',m.mem_read(base+24,4))
    for name,v,aux,expected in CASES:
        m.mem_write(out-8,b'\xa5'*8+b'\x99'*32+b'\x5a'*8)
        n=call(m,fn,NAMES.index(name),v,aux,out)
        assert n==len(expected) and bytes(m.mem_read(out,n))==expected.encode()
        assert bytes(m.mem_read(out-8,8))==b'\xa5'*8
        assert bytes(m.mem_read(out+n,32-n))==b'\x99'*(32-n)
        assert bytes(m.mem_read(out+32,8))==b'\x5a'*8
    # Evict the settings page with channel editor, reload rather than reuse a pointer.
    assert call(m,load,18,base,2)>0
    assert call(m,load,20,base,1)>0
    (fn,)=struct.unpack('<I',m.mem_read(base+24,4))
    assert call(m,fn,NAMES.index('RxCts'),0o23,3,out)==5
    assert bytes(m.mem_read(out,5))==b'D023I'
