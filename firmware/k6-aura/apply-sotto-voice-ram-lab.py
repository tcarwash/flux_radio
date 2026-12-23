#!/usr/bin/env python3
"""Opt-in research-only RAM0 layout for BlowFang-host TX voice lab.

The blowfang-host launcher never exposes Spectrum/Satellite. Reduce their
unused App buffers (608+254B) and move the ABI-identical 708B mailbox bus
into RAM0, explicitly reinitializing its lone nonzero field *after* the
RAM0 linker section is zeroed on boot. Preserve TX 1+RX 4 mailbox slots,
UART receive capacity, module stack and all radio-side restoration rules.
Never apply to a normal build, native Inbox, or a non-Blowfang launcher.
"""
from pathlib import Path
ROOT=Path(__file__).parent/'build/aura-fd6818b-port/src'

def patch(filename,old,new):
    p=ROOT/filename
    s=p.read_text()
    if new in s:return
    if s.count(old)!=1:raise SystemExit(f'RAM lab anchor missing/ambiguous {filename}: {old[:95]}')
    p.write_text(s.replace(old,new,1))

patch('flash_map.rs',
      '#[cfg(not(feature = "pager-only"))]\npub const MAX_SATELLITES: usize = 20;',
      '#[cfg(all(not(feature = "pager-only"),not(k6_sotto_voice_ram_lab)))]\npub const MAX_SATELLITES: usize = 20;')
patch('flash_map.rs',
      '#[cfg(feature = "pager-only")]\npub const MAX_SATELLITES: usize = 1;',
      '#[cfg(any(feature = "pager-only",k6_sotto_voice_ram_lab))]\npub const MAX_SATELLITES: usize = 1;')
patch('app/spectrum.rs',
      '#[cfg(not(feature = "pager-only"))]\nconst MAX_BINS: usize = 128;',
      '#[cfg(all(not(feature = "pager-only"),not(k6_sotto_voice_ram_lab)))]\nconst MAX_BINS: usize = 128;')
patch('app/spectrum.rs',
      '#[cfg(feature = "pager-only")]\nconst MAX_BINS: usize = 1;',
      '#[cfg(any(feature = "pager-only",k6_sotto_voice_ram_lab))]\nconst MAX_BINS: usize = 1;')
patch('app/spectrum.rs',
      'pub(super) fn enter(app: &mut App, syst: &mut SYST) {\n    let centre_hz',
      'pub(super) fn enter(app: &mut App, syst: &mut SYST) {\n    #[cfg(k6_sotto_voice_ram_lab)] {let _=(app,syst);return;}\n    let centre_hz')
# The no-load RAM0 section is explicitly cleared on boot. The ordinary
# mailbox initializer has tx.version=1; the other 707B are all zero.
# We restore that one byte immediately after the RAM0 memset, *before*
# cable serial/GUI/module code can access the packet service.
patch('app/pager.rs',
      '#[cfg(all(k6_packet_mailbox, not(k6_shared_resident)))]\nstatic mut K6MB_BUS: K6MbBus = K6MbBus {',
      '#[cfg(all(k6_packet_mailbox, not(k6_shared_resident)))]\n#[cfg_attr(k6_sotto_voice_ram_lab, link_section=".ram0")]\nstatic mut K6MB_BUS: K6MbBus = K6MbBus {')
patch('app/pager.rs',
      '/// CRC-16/CCITT-FALSE step: fold one byte into a running CRC.',
      '''/// Voice-lab mailbox moved into NOLOAD RAM0: the boot scrub makes all
/// bytes zero, so explicitly restore the normal bus' only nonzero reset
/// field. Call exactly once before interrupts and serial CPS are enabled.
#[cfg(k6_sotto_voice_ram_lab)]
pub(crate) unsafe fn init_voice_lab_packet_bus() {
    // The ABI layout remains 1 TX + 4 RX 128-byte entries.
    const _: () = assert!(core::mem::size_of::<K6MbBus>() == 708);
    unsafe { (*core::ptr::addr_of_mut!(K6MB_BUS)).tx.version = 1; }
}

/// CRC-16/CCITT-FALSE step: fold one byte into a running CRC.''')
patch('main.rs',
      '''        while p<end { core::ptr::write_volatile(p,0); p=p.add(1); }
    }
''',
      '''        while p<end { core::ptr::write_volatile(p,0); p=p.add(1); }
    }
    #[cfg(k6_sotto_voice_ram_lab)]
    unsafe { app::pager::init_voice_lab_packet_bus(); }
''')
patch('cps/live.rs',
      '#[cfg_attr(k6_sotto_ram0_state, link_section=".ram0")]\nstatic mut MIC_RESULT_BASE64',
      '#[cfg_attr(all(k6_sotto_ram0_state,not(k6_sotto_voice_ram_lab)), link_section=".ram0")]\nstatic mut MIC_RESULT_BASE64')
print('Voice RAM lab: 1 satellite, 1 spectrum bin, full mailbox relocated to RAM0, UART/module stack unchanged')
