#!/usr/bin/env python3
"""Install the opted-in native Inbox and one C-owned API27 resident into Aura.

Only invoked by the FD6818B builder with K6_NATIVE_INBOX=1. Idempotent on
source and C archive, fail-closed on altered anchors. Never accesses a radio.
The normal image is unchanged; all added Rust code is cfg(k6_native_inbox).
"""
from __future__ import annotations
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from k6_native_inbox_probe import apply as apply_inbox
from k6_shared_vfo_badge_probe import BADGE, ANCHOR as BADGE_ANCHOR

MAIN_INIT = '''    // K6_NATIVE_INBOX_RESIDENT_BEGIN: only the opt-in host owns notifications.
    #[cfg(k6_native_inbox)]
    extern "C" {
        fn k6_shared_probe_init() -> i32;
        fn k6_shared_probe_battery(bars: u32) -> i32;
        fn k6_shared_probe_packet_failure() -> i32;
    }
    #[cfg(k6_native_inbox)]
    let shared_probe_ready = unsafe { k6_shared_probe_init() == 0 };
'''
MAIN_BATTERY = '''            #[cfg(k6_native_inbox)]
            if shared_probe_ready {
                let _ = unsafe { k6_shared_probe_battery(u32::from(app.battery_bars())) };
            }
'''
MAIN_PACKET = '''        // Host-only observation: an actual failed API27 TX generation, no text.
        #[cfg(k6_native_inbox)]
        if shared_probe_ready && due.every_100ms {
            let _ = unsafe { k6_shared_probe_packet_failure() };
        }
'''

FLAGS = (
    '--target=thumbv6m-none-eabi', '-mcpu=cortex-m0', '-mthumb',
    '-Oz', '-ffreestanding', '-fno-builtin',
    '-ffunction-sections', '-fdata-sections',
)

def one_or_installed(s: str, marker: str, anchor: str, replacement: str) -> str:
    if marker in s:
        if s.count(marker) != 1 or replacement not in s:
            raise ValueError(f'incomplete or duplicated native resident hook: {marker}')
        return s
    if s.count(anchor)!=1:
        raise ValueError(f'expected one native resident anchor: {anchor[:90]}')
    return s.replace(anchor, replacement, 1)

def patch_main(work: Path):
    main=work/'src/main.rs'
    s=main.read_text()
    if 'k6_shared_probe_init' in s and 'K6_NATIVE_INBOX_RESIDENT_BEGIN' not in s:
        raise ValueError('foreign/unguarded shared-resident initializer already present')
    s=one_or_installed(
        s,'K6_NATIVE_INBOX_RESIDENT_BEGIN',
        '    // scheduler + main loop\n    let mut scheduler = scheduler::Scheduler::new();',
        '    // scheduler + main loop\n'+MAIN_INIT+'    let mut scheduler = scheduler::Scheduler::new();')
    s=one_or_installed(
        s,'let _ = unsafe { k6_shared_probe_battery(',
        '            app.poll_battery();',
        '            app.poll_battery();\n'+MAIN_BATTERY.rstrip())
    s=one_or_installed(
        s,'let _ = unsafe { k6_shared_probe_packet_failure() };',
        '        let due = scheduler.tick();\n        #[cfg(k6_live_serial)]',
        '        let due = scheduler.tick();\n'+MAIN_PACKET.rstrip()+'\n        #[cfg(k6_live_serial)]')
    if s!=main.read_text():main.write_text(s)

def patch_badge(work: Path):
    p=work/'src/ui/standby.rs'
    s=p.read_text()
    if 'K6_SHARED_VFO_BADGE_BEGIN' in s:
        if s.count('K6_SHARED_VFO_BADGE_BEGIN')!=1 or 'k6_shared_vfo_unread' not in s:
            raise ValueError('ambiguous previously installed VFO badge')
        return
    if s.count(BADGE_ANCHOR)!=1:
        raise ValueError('VFO status bar location missing')
    p.write_text(s.replace(BADGE_ANCHOR,BADGE_ANCHOR+BADGE,1))

def link_c(work: Path, source: str, name: str):
    archive=work/'lib/libsotto_k6.a'
    obj=work/'lib'/f'{name}.o'
    diagnostics = (['-DK6_INBOX_SERIAL_TEST=1']
                   if source == 'k6_shared_resident_probe.c'
                   and os.environ.get('K6_INBOX_SERIAL_TEST') == '1' else [])
    # Keep the shared C Inbox resident in the same LTO mode as the loader.
    # The Rust runtime and compiler builtins are still linked normally.
    lto_mode = os.environ.get('K6_C_LTO', '0')
    if lto_mode not in ('0', '1', '2'):
        raise ValueError('K6_C_LTO must be 0, 1, or 2')
    lto = (['-flto=thin'] if lto_mode == '1' else
           ['-flto=full'] if lto_mode == '2' else [])
    subprocess.run(['clang',*FLAGS,*lto,*diagnostics,'-I',str(ROOT/'c/k6/mod'),
        '-c',str(ROOT/'c/k6/mod'/source),'-o',str(obj)],check=True)
    subprocess.run(['llvm-ar','r',str(archive),str(obj)],check=True)
    subprocess.run(['llvm-ar','s',str(archive)],check=True)

def apply(work: Path):
    if work.name!='aura-fd6818b-port' or work.parent.name!='build':
        raise ValueError('builder-only: expected pinned Aura generated host directory')
    entry_work=work
    work=work.resolve()
    needed=['src/main.rs','src/app/pager.rs','src/app/keys.rs',
            'src/ui/standby.rs','lib/libsotto_k6.a']
    if not all((work/name).is_file() for name in needed):
        raise ValueError('incomplete generated Aura host/archive')
    if '#[link_name = "K6_SHARED_RESIDENT"]' not in (work/'src/app/pager.rs').read_text():
        raise ValueError('Rust API27 C-owned packet prefix is missing')
    # No filesystem mutation until critical source and archive preflight pass.
    patch_main(work)
    patch_badge(work)
    link_c(work,'k6_shared_resident_probe.c','k6_shared_resident_probe')
    link_c(work,'k6_shared_vfo_readout.c','k6_shared_vfo_readout')
    apply_inbox(entry_work,builder=True)
    members=subprocess.check_output(['llvm-ar','t',str(work/'lib/libsotto_k6.a')],
                                     text=True).splitlines()
    for name in ('k6_shared_resident_probe.o','k6_shared_vfo_readout.o',
                 'k6_native_inbox_host.o'):
        if members.count(name)!=1:
            raise ValueError('exactly one resident C object required: '+name)
    print('native inbox linked: one 976-byte C owner, VFO marker, local-key UI')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work',type=Path)
    apply(parser.parse_args().work)
