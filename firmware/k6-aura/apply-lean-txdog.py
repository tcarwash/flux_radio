#!/usr/bin/env python3
"""Opt-in real watchdog for the lean Flux host, not the legacy lean pager."""
from pathlib import Path
root=Path(__file__).parent/'build/aura-fd6818b-port/src'
p=root/'hal/txdog.rs';s=p.read_text()
s=s.replace('#[cfg(not(feature = "lean"))]', '#[cfg(any(not(feature = "lean"), k6_lean_txdog))]')
s=s.replace('#[cfg(feature = "lean")]', '#[cfg(all(feature = "lean", not(k6_lean_txdog)))]')
# Do not permit a second key-up to replace an already armed deadline.
if 'if KEYED_AT.load(Ordering::Relaxed) != 0 { return; }' not in s:
    s=s.replace('    arm(ARM_TX, true);\n    LIMIT.store', '    if KEYED_AT.load(Ordering::Relaxed) != 0 { return; }\n    arm(ARM_TX, true);\n    LIMIT.store')
# Explicit readiness for fail-closed TX in the opt-in build.
# Record the initialization branch and vector readback before restoring mapping.
# No changes to the remap or watchdog acceptance criteria.
if 'static INSTALL_STAGE:' not in s:
    s=s.replace('static LIVE: AtomicBool', '''static INSTALL_STAGE: AtomicU32 = AtomicU32::new(0);
static INSTALL_READBACK: AtomicU32 = AtomicU32::new(0);
static LIVE: AtomicBool''',1)
    s=s.replace('    let n = note_addr();','    INSTALL_STAGE.store(1, Ordering::Relaxed);\n    let n = note_addr();',1)
    s=s.replace('        return (note, cfgr1, false); // system flash','        INSTALL_STAGE.store(2, Ordering::Relaxed);\n        return (note, cfgr1, false); // system flash',1)
    s=s.replace('    if !ok {\n        remap(cfgr1);','''    let bits = (rd(4 * V_HARDFAULT) == rd(SRAM0 + 4 * V_HARDFAULT)) as u32
        | (((rd(4 * V_TIM14) == rd(SRAM0 + 4 * V_TIM14)) as u32)<<1)
        | (((rd(4 * V_HARDFAULT) != rd(BOOT_VEC + 4 * V_HARDFAULT)) as u32)<<2);
    INSTALL_READBACK.store(bits | ((rd(SYSCFG_CFGR1)&3)<<8), Ordering::Relaxed);
    if !ok {
        INSTALL_STAGE.store(3, Ordering::Relaxed);
        remap(cfgr1);''',1)
    s=s.replace('    LIVE.store(true, Ordering::Relaxed);','    INSTALL_STAGE.store(4, Ordering::Relaxed);\n    LIVE.store(true, Ordering::Relaxed);',1)
    s += '''\n#[cfg(k6_lean_txdog)]
pub fn install_status() -> [u32;5] {
    [INSTALL_STAGE.load(Ordering::Relaxed), BOOT.load(Ordering::Relaxed),
     INSTALL_READBACK.load(Ordering::Relaxed), rd(SYSCFG_CFGR1), REMAP as u32]
}
'''
old_ready='pub fn ready() -> bool { LIVE.load(Ordering::Relaxed) }'
new_ready='''pub fn ready() -> bool {
    LIVE.load(Ordering::Relaxed)
        && INSTALL_STAGE.load(Ordering::Relaxed)==4
        && INSTALL_READBACK.load(Ordering::Relaxed)==0x307
        && BOOT_CFGR1.load(Ordering::Relaxed)&3==2
}'''
if 'pub fn ready()' not in s:s+='\n#[cfg(k6_lean_txdog)]\n'+new_ready+'\n'
else:s=s.replace(old_ready,new_ready,1)
if 'pub fn last_reset_note()' not in s:
    s+='''\n#[cfg(k6_lean_txdog)]
pub fn last_reset_note() -> [u32;3] {
    [NOTE_K.load(Ordering::Relaxed), NOTE_A.load(Ordering::Relaxed), NOTE_B.load(Ordering::Relaxed)]
}
'''

p.write_text(s)
p=root/'main.rs';s=p.read_text();import re
s=re.sub(r'#\[cfg\(not\(feature = "lean"\)\)\](\s+hal::txdog::(?:install|poll)\(\);)',r'#[cfg(any(not(feature = "lean"), k6_lean_txdog))]\1',s);p.write_text(s)
p=root/'device/radio.rs';s=p.read_text()
for name in ['enter_tx','enter_tx_keyed']:
 a=f'pub fn {name}(&mut self, syst: &mut SYST) -> bool {{'
 b=a+'\n        #[cfg(k6_lean_txdog)]\n        if !crate::hal::txdog::ready() { return false; }'
 if b not in s:s=s.replace(a,b,1)
# SSTV is not included in lean host, keep its own contract intact.
p.write_text(s)
