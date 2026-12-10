#!/usr/bin/env python3
"""Offline linked-component inventory and wide-SURF overlay sizing; never installs."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parents[1]
ARENA=11776;STATE=2880;CALLBACK=1040;RENDER=3072;IQ=2692+1304;ENVELOPE=32
GROUPS={
 'settings interaction and value dispatch': (r'aura::app::keys::dispatch_settings(?:$|_group)',r'aura::app::settings_ops::(?:current_value|apply|adjust)$',r'aura::ui::settings::SettingsSource.*::value$'),
 'module screen renderer':(r'aura::ui::pager::draw_mod_page$',),
 'standby and Designer renderer':(r'aura::ui::standby::draw_(?:flat_widget|vfo_band)',r'aura::ui::designer::draw::'),
 'live command dispatch':(r'aura::cps::live::dispatch_(?:v2_)?on_stack$',),
 'legacy programming and cable sessions':(r'aura::cps::run_(?:session::|cable_session_inner$)',r'aura::cps::SystemInstall>::command$'),
 'main and construction':(r'aura::(?:__cortex_m_rt_main|place_app)$',),
}

def inventory(elf):
    groups={name:[] for name in GROUPS}
    seen=set()
    for line in subprocess.check_output(['llvm-nm','-S','--demangle',str(elf)],text=True).splitlines():
        m=re.match(r'^([0-9a-fA-F]+) ([0-9a-fA-F]+) [tT] (.*)$',line)
        if not m:continue
        addr,size,name=int(m[1],16),int(m[2],16),m[3]
        if not size or (addr,size) in seen:continue
        for group,patterns in GROUPS.items():
            if any(re.search(p,name) for p in patterns):
                groups[group].append({'symbol':name.split('::<',1)[0],'bytes':size});seen.add((addr,size));break
    return {k:{'named_text_bytes':sum(s['bytes'] for s in v),'symbols':v} for k,v in groups.items()}


def probe(elf):
    syms=subprocess.check_output(['llvm-nm',str(elf)],text=True)
    sym=next(int(l.split()[0],16) for l in syms.splitlines() if l.endswith(' T k6_scan_draw_overlay'))
    results=[];k=ROOT/'c/k6'
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp);src=d/'engine.c';src.write_text('#define K6_SCAN_DSP_HOST 1\n#define K6_MODULE_LEVEL 34\n#include "mod/surf.c"\n__attribute__((section(".kp_tab"),used)) const uintptr_t kp_tab[]={0x0118504bu,(uintptr_t)kp_tab,(uintptr_t)k6_scan_surf_main};\n')
        for split in (False,True):
            obj=d/'engine.o';image=d/'engine.elf';binary=d/'engine.bin'
            flags=['-DK6_SURF_DRAW_PAGE'] if split else []
            subprocess.run(['clang','--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb','-Oz','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections','-I'+str(k),'-I'+str(ROOT/'c'),*flags,'-c',str(src),'-o',str(obj)],check=True)
            imports=[f'--defsym=k6_scan_draw_overlay={sym|1:#x}'] if split else []
            subprocess.run(['ld.lld','--gc-sections','-T',str(k/'kp.ld'),'--defsym=KP_ORG=0x20001814','-e','kp_tab',*imports,'-o',str(image),str(obj)],check=True)
            subprocess.run(['llvm-objcopy','-O','binary','--only-section=.page',str(image),str(binary)],check=True)
            size=binary.stat().st_size+ENVELOPE
            results.append({'renderer':'separate' if split else 'included','envelope_bytes':size,'spare_without_launcher_or_workspace':ARENA-STATE-CALLBACK-size,'spare_with_iq':ARENA-STATE-CALLBACK-IQ-size,'spare_with_separate_renderer':ARENA-STATE-CALLBACK-(RENDER if split else 0)-size})
    return results

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('elf',type=Path);p.add_argument('--probe-surf',action='store_true');a=p.parse_args();r={'research_only':True,'groups':inventory(a.elf),'arena_bytes':ARENA,'state_bytes':STATE,'callback_stack_bytes':CALLBACK,'iq_workspace_bytes':IQ,'renderer_lease_bytes':RENDER}
    if a.probe_surf:r['surf_link_only']=probe(a.elf)
    print(json.dumps(r,indent=2))
