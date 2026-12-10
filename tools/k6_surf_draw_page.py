"""Compile the wide SURF render page from the existing renderer, offline only."""
import subprocess
import tempfile
import struct
from pathlib import Path
from k6_system_page_layout import layout
from modem import k6mod
ROOT=Path(__file__).resolve().parents[1]


def envelope(base,identity):
    if base%4 or len(identity)!=8:raise ValueError('bad placement or identity')
    p=layout(True)[1][22];dst=base+p['offset'];k=ROOT/'c/k6'
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp);o=d/'page.o';elf=d/'page.elf';b=d/'page.bin'
        subprocess.run(['clang','--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb','-Oz','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections','-I'+str(k),'-I'+str(ROOT/'c'),'-c',str(k/'surf_draw_page.c'),'-o',str(o)],check=True)
        subprocess.run(['ld.lld','--gc-sections','-T',str(k/'kp.ld'),f'--defsym=KP_ORG={dst+16:#x}','-e','kp_tab','-o',str(elf),str(o)],check=True)
        subprocess.run(['llvm-objcopy','-O','binary','--only-section=.page',str(elf),str(b)],check=True)
        code=b.read_bytes()
    magic,org,entry=struct.unpack_from('<III',code)
    if magic!=0x0116504b or org!=dst+16 or not entry&1 or not org+12<=entry-1<=org+len(code)-2:raise ValueError('bad draw table')
    data=k6mod.image(code+identity,0,1,None,level=1,lib=0,page=True,magic=b'K6S')
    if len(data)>p['capacity']:raise ValueError('wide SURF page too large')
    return data
