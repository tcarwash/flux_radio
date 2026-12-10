"""Portable presentation parity; exact linked M0 page exercised separately."""
import ctypes as C
import subprocess,struct
import pytest
from test_flux_settings import COMMON,BASE,STOP,OLD_IDS
CASES=[
 ('Step',0,1250,'12.50k'),('TxPr',3,1,'EL'),('TxPr',3,0,'HIGH'),
 ('Tdr',1,0,'ON'),('Wn',0,0,'WIDE'),('ScanMd',2,0,'STOP'),
 ('Rit',-3,0,'-30Hz'),('Rit',3,0,'+30Hz'),('VoxDly',8,0,'1.3S'),
 ('Rptrl',5,0,'500MS'),('AprsPath',0,0,'W1-1,W2-1'),('AprsSsid',15,0,'-15'),
 ('Sql',9,0,'9'),('Rtone',0,1750,'1750Hz'),('Save',0,0,'OFF'),
 ('BattCal',0,742,'7.42V'),('BattCal',0,0,'0.00V'),
 ('Offse',600000,0,'0.6000'),('Offse',5000000,0,'5.0000'),
 ('AprsFreq',144390000,0,'144.390'),('AprsDevInfo',0,0,'OFF'),
 ('AprsBatVolt',1,0,'ON'),('ChipId',0,0,'0x0000'),('ChipId',0xabcd,0,'0xABCD'),
 ('Reset',0,0,''),('Reset',0,1,'Sure? MENU'),
]
# Match prior Rust degree/minutes conversion, including the unset sentinel.
for name in ('AprsLat','AprsLon'):
    for v in (0,1,-1,100000,-12234567,4599999,-9000000,18000000,2147483647):
        a=abs(v);m=(a%100000)*60
        expected='----' if v==2147483647 else f"{'-' if v<0 else ''}{a//100000}*{m//100000:02}.{m%100000//1000:02}'"
        CASES.append((name,v,0,expected))
for name in ('RxCts','TxCts'):
    CASES += [(name,0,0,'OFF'),(name,670,1,'67.0Hz'),(name,2541,1,'254.1Hz')]
    for code in (0,0o23,0o754,0o777):
        for inv in (0,1):CASES.append((name,code,2+inv,f"D{code:03o}{'I' if inv else 'N'}"))

@pytest.fixture(scope='module',params=['native','cortex-m4'])
def formatter(request,tmp_path_factory):
    d=tmp_path_factory.mktemp('view-'+request.param);src=COMMON/'flux_settings_view.c'
    if request.param=='native':
        so=d/'view.so';subprocess.run(['cc','-std=c11','-shared','-fPIC','-O2','-Wall','-Wextra','-Werror',str(src),'-o',str(so)],check=True)
        lib=C.CDLL(str(so));f=lib.flux_settings_format;f.argtypes=[C.c_uint,C.c_int32,C.c_uint32,C.c_void_p];f.restype=C.c_int
        def run(i,v,a):
            buf=C.create_string_buffer(b'\xa5'*8+b'\x99'*32+b'\x5a'*8,48)
            n=f(i,v,a,C.byref(buf,8))
            assert -1<=n<=32 and buf.raw[:8]==b'\xa5'*8 and buf.raw[40:]==b'\x5a'*8
            if n>=0:assert buf.raw[8+n:40]==b'\x99'*(32-n)
            return n,buf.raw[8:8+max(n,0)]
        return run
    import unicorn as u
    from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
    o=d/'view.o';elf=d/'view.elf';b=d/'view.bin'
    subprocess.run(['clang','--target=thumbv7em-none-eabi','-mcpu=cortex-m4','-mthumb','-Oz','-ffreestanding','-Wall','-Wextra','-Werror','-c',str(src),'-o',str(o)],check=True)
    subprocess.run(['ld.lld',f'-Ttext={BASE:#x}','-e','flux_settings_format','-o',str(elf),str(o)],check=True)
    subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(b)],check=True)
    entry=int(next(l.split()[0] for l in subprocess.check_output(['llvm-nm',str(elf)],text=True).splitlines() if l.endswith(' T flux_settings_format')),16)
    m=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_THUMB|u.UC_MODE_MCLASS);m.mem_map(0x08000000,0x40000);m.mem_write(BASE,b.read_bytes());m.mem_map(0x20000000,0x8000);out=0x20001008
    def run(i,v,a):
        m.mem_write(out-8,b'\xa5'*8+b'\x99'*32+b'\x5a'*8)
        for r,x in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3),(i,v,a,out)):m.reg_write(r,x&0xffffffff)
        m.reg_write(UC_ARM_REG_SP,0x20007ff0);m.reg_write(UC_ARM_REG_LR,STOP|1);m.emu_start(entry|1,STOP,count=10000);assert m.reg_read(UC_ARM_REG_PC)==STOP
        n=C.c_int32(m.reg_read(UC_ARM_REG_R0)).value
        assert -1<=n<=32 and bytes(m.mem_read(out-8,8))==b'\xa5'*8 and bytes(m.mem_read(out+32,8))==b'\x5a'*8
        if n>=0:assert bytes(m.mem_read(out+n,32-n))==b'\x99'*(32-n)
        return n,bytes(m.mem_read(out,max(n,0)))
    return run

def test_format_parity(formatter):
    for name,v,aux,expected in CASES:
        assert formatter(OLD_IDS.index(name),v,aux)==(len(expected),expected.encode())

def test_bounds(formatter):
    for id in (58,255,0xffffffff):assert formatter(id,0,0)==(-1,b'')
    for aux in (4,255,0xffffffff):assert formatter(OLD_IDS.index('TxCts'),0,aux)==(-1,b'')
    for id in range(58):
        for v in (-2147483648,2147483647,0):
            for aux in (0,0xffffffff):
                formatter(id,v,aux) # canaries ensure bounded write even with invalid domain
