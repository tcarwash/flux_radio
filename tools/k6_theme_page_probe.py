#!/usr/bin/env python3
"""Offline, unregistered Designer parser placement/size probe, no radio I/O."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'firmware/k6-aura/theme-page-probe.rs'


def build(origin, *, v9_only=False):
    if origin%4 or not 0x20000000<=origin<0x20008000:raise ValueError('bad probe origin')
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp);a=d/'lib.a';src=d/'table.c';o=d/'table.o';elf=d/'probe.elf';binary=d/'code.bin'
        src.write_text('#include <stdint.h>\nextern int theme_page_open(void*,void*,void*);\n__attribute__((section(".kp_tab"),used)) const uintptr_t kp_tab[]={0x0117504bu,(uintptr_t)kp_tab,(uintptr_t)theme_page_open};\n')
        subprocess.run(['rustc','--edition=2021',*(['--cfg','k6_theme_v9_only'] if v9_only else []),'--target','thumbv6m-none-eabi','--crate-type','staticlib','-C','opt-level=z','-C','lto=fat','-C','codegen-units=1','-C','panic=abort',str(SOURCE),'-o',str(a)],check=True)
        subprocess.run(['clang','--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb','-Oz','-ffreestanding','-c',str(src),'-o',str(o)],check=True)
        subprocess.run(['ld.lld','--gc-sections','-T',str(ROOT/'c/k6/kp.ld'),f'--defsym=KP_ORG={origin:#x}','-e','kp_tab','-o',str(elf),str(o),str(a)],check=True)
        subprocess.run(['llvm-objcopy','-O','binary','--only-section=.page',str(elf),str(binary)],check=True)
        data=binary.read_bytes()
    return data


def budget(code_bytes,upload=8192,arena=11776,stack_guard=4096):
    # Existing signed envelope costs 24 B; system envelope/identity costs 32.
    # Stack is not included in the upload or executable image.
    return {'code_bytes':code_bytes,'system_envelope_bytes':code_bytes+32,'upload_envelope_bytes':upload+24,'arena_bytes':arena,'stack_guard_bytes':stack_guard,'spare_with_upload_and_code':arena-upload-24-code_bytes-32,'spare_with_guard':arena-upload-24-code_bytes-32-stack_guard}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--origin',type=lambda x:int(x,0),default=0x20002000);a=p.parse_args();data=build(a.origin);print(json.dumps({'research_only':True,'registered':False,**budget(len(data))},indent=2))
