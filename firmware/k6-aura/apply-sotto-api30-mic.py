#!/usr/bin/env python3
"""Opt-in API30 PA11 PCM microphone service; keeps API26-31 offsets intact."""
from pathlib import Path
import os

here=Path(__file__).resolve().parent
work=Path(os.environ.get('K6_RX4800_WORK',here/'build/aura-fd6818b-port')).resolve()
src=work/'src'
pager=src/'app/pager.rs'
txdog=src/'hal/txdog.rs'
hal=src/'hal/mod.rs'
s=pager.read_text()
if '// SOTTO_API29_ASYNC_FSK_BEGIN' not in s or '// SOTTO_API28_RESOURCES_BEGIN' not in s:
    raise SystemExit('Sotto API30 requires enabled API28+29+31 overlays')
def sub_once(s,old,new):
    if new in s:return s
    if s.count(old)!=1:raise SystemExit('Sotto API30 overlay anchor changed '+repr(old[:90]))
    return s.replace(old,new,1)
# The full API28-31 expanded-arena profile can reclaim more than 100 B of
# protected SRAM0 by moving only persistent control state, never module code,
# IRQ vectors, or its stack. K6_RAM0=stack leaves this cfg disabled.
if 'static mut MOD_CTX: ModCtx = ModCtx {' in s:
    s=sub_once(s,'static mut MOD_CTX: ModCtx = ModCtx {',
        '#[cfg_attr(k6_sotto_ram0_state, link_section=".ram0")]\n'
        'static mut MOD_CTX: ModCtx = ModCtx {')
s=sub_once(s,'    mic_stream: mod_sotto_mic_unavailable,',
           '    mic_stream: mod_sotto_mic_stream,')
s=sub_once(s,'    unsafe{sotto_tx29_cleanup();}\n',
           '    unsafe{sotto_tx29_cleanup();}\n'
           '    #[cfg(k6_sotto_mic)]\n'
           '    unsafe{sotto_mic_stop();}\n')
s=sub_once(s,'fn run_module(app: &mut App, syst: &mut SYST) {\n',
           'fn run_module(app: &mut App, syst: &mut SYST) {\n'
           '    #[cfg(k6_sotto_mic)]\n'
           '    unsafe{SOTTO_MIC_ROUTE=false;SOTTO_GP0_ROUTE=false;}\n'
           '    // Everyday firmware only installs modules up to its own API level, so the voice module\n'
           '    // is installed as level 23 and gets the services of level 30 here.\n'
           '    #[cfg(k6_sotto_gp0_gate)]\n'
           '    unsafe{if *arena::base().add(12)==23{*arena::base().add(12)=30;}}\n')
body=(here/'sotto-api30-mic.rs.inc').read_text()
if '// SOTTO_API30_MIC_BEGIN' not in s:s+='\n'+body+'\n'
# ACTION_IDS stays in ordinary .bss; preserve scarce protected SRAM0 for IRQ state.
pager.write_text(s)
# Live serial uses a dedicated bounded cancel decoder; on profiles enabling
# both LIVE_SERIAL and Sotto, it can live in protected RAM0 without sharing
# either the PCM ring or radio module scratch.
live=src/'cps/live.rs'
if live.exists():
    l=live.read_text()
    if 'static mut CANCEL:CancelState=CancelState::empty();' in l:
        l=sub_once(l,'static mut CANCEL:CancelState=CancelState::empty();',
            '#[cfg_attr(k6_sotto_ram0_state, link_section=".ram0")]\n'
            'static mut CANCEL:CancelState=CancelState::empty();')
        live.write_text(l)
mods=hal.read_text()
if 'pub mod pcm_capture;' not in mods:
    mods+='\n#[cfg(k6_sotto_mic)]\npub mod pcm_capture;\n'
if 'pub mod gp0_capture;' not in mods:
    mods+='#[cfg(k6_sotto_mic)]\npub mod gp0_capture;\n'
hal.write_text(mods)
capture=src/'hal/pcm_capture.rs'
capture.write_text((here/'sotto-api30-pcm-capture.rs').read_text())
gp0=src/'hal/gp0_capture.rs'
gate=os.environ.get('K6_SOTTO_GP0_GATE','0')=='1'
gp0.write_text((here/('sotto-api30-gate-capture.rs' if gate else 'sotto-api30-gp0-capture.rs')).read_text())
t=txdog.read_text()
if '    super::pcm_capture::stop();\n    KEYED_AT.store' in t:
    if '    super::gp0_capture::stop();' not in t:
        t=sub_once(t,'    super::pcm_capture::stop();\n    KEYED_AT.store',
            '    super::gp0_capture::stop();\n'
            '    super::pcm_capture::stop();\n'
            '    KEYED_AT.store')
else:
    t=sub_once(t,'pub fn unkeyed() {\n    KEYED_AT.store',
        'pub fn unkeyed() {\n'
        '    #[cfg(k6_sotto_mic)]\n'
        '    super::gp0_capture::stop();\n'
        '    #[cfg(k6_sotto_mic)]\n'
        '    super::pcm_capture::stop();\n'
        '    KEYED_AT.store')
if '// SOTTO_API30_PCM_VECTOR_BEGIN' not in t:
    t+="""
// SOTTO_API30_PCM_VECTOR_BEGIN
// TIM17 interrupt vector is borrowed only while TXDOG remaps SRAM.
#[cfg(k6_sotto_mic)]
pub fn pcm_vector(on:bool,handler:u32)->bool{
    let a=SRAM0+4*(16+22);
    if on {
        if !LIVE.load(Ordering::Relaxed)
           || ARMED.load(Ordering::Relaxed)&ARM_TX==0
           || rd(SYSCFG_CFGR1)&3!=3
           || rd(a)!=rd(BOOT_VEC+4*(16+22)) {return false;}
        wr(a,handler);
        if rd(4*(16+22))!=handler {
            wr(a,rd(BOOT_VEC+4*(16+22)));
            return false;
        }
        true
    } else {
        wr(a,rd(BOOT_VEC+4*(16+22)));
        true
    }
}
// SOTTO_API30_PCM_VECTOR_END
"""
if '// SOTTO_API30_GP0_VECTOR_BEGIN' not in t:
    t+="""
// SOTTO_API30_GP0_VECTOR_BEGIN
// DMA1 channel1 IRQ9 is borrowed only while the module TX watchdog owns SRAM vectors.
#[cfg(k6_sotto_mic)]
pub fn gp0_vector(on:bool,handler:u32)->bool{
    let a=SRAM0+4*(16+9);
    if on {
        if !LIVE.load(Ordering::Relaxed)
           || ARMED.load(Ordering::Relaxed)&ARM_TX==0
           || rd(SYSCFG_CFGR1)&3!=3
           || rd(a)!=rd(BOOT_VEC+4*(16+9)) {return false;}
        wr(a,handler);
        if rd(4*(16+9))!=handler {
            wr(a,rd(BOOT_VEC+4*(16+9)));
            return false;
        }
        true
    } else {
        wr(a,rd(BOOT_VEC+4*(16+9)));
        true
    }
}
// SOTTO_API30_GP0_VECTOR_END
"""
txdog.write_text(t)
print('Applied experimental API30 TIM17/PA11 microphone ISR service')
