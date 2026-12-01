#!/usr/bin/env python3
"""Experimental persisted-ID resident RX-metadata dispatch; no RF permissions."""
from pathlib import Path
src=Path(__file__).parent/'build/aura-fd6818b-port/src'
def edit(path, old, new):
    p=src/path
    s=p.read_text()
    if new in s: return
    if s.count(old)!=1: raise SystemExit(f'{path}: missing/ambiguous anchor: {old}')
    p.write_text(s.replace(old,new,1))

# These old helpers remain for compatibility with the separate legacy probe.
edit('app/pager.rs', 'pub(super) fn resident_probe_slot() -> i32 {',
'''pub(super) fn resident_probe_slot() -> i32 { resident_mode_slot(41) }
#[cfg(all(feature = "blowfang-host", not(k6_no_fsk_rx), k6_vfo_probe, k6_vfo_spi_probe))]
pub(super) fn resident_mode_slot(id: u32) -> i32 {''')
edit('app/pager.rs','unsafe { kl_find_resident(41, &LIB_FL) }','unsafe { kl_find_resident(id, &LIB_FL) }')
edit('app/pager.rs', 'pub(super) fn resident_probe_load(slot: i32, cap: usize, info: &mut crate::vfo_mode_runtime::ResidentInfo) -> i32 {',
'''pub(super) fn resident_probe_load(slot: i32, cap: usize, info: &mut crate::vfo_mode_runtime::ResidentInfo) -> i32 {
    resident_mode_load(41, slot, cap, info)
}
#[cfg(all(feature = "blowfang-host", not(k6_no_fsk_rx), k6_vfo_probe, k6_vfo_spi_probe))]
pub(super) fn resident_mode_load(id: u32, slot: i32, cap: usize, info: &mut crate::vfo_mode_runtime::ResidentInfo) -> i32 {''')
edit('app/pager.rs','kl_load_resident(slot, &LIB_FL, arena::base(), cap as u32, 41, info)','kl_load_resident(slot, &LIB_FL, arena::base(), cap as u32, id, info)')
edit('app/mod.rs','    pub fn resident_probe_slot(&self) -> i32 { pager::resident_probe_slot() }',
'''    pub fn resident_probe_slot(&self) -> i32 { pager::resident_probe_slot() }
    #[cfg(k6_logical_resident)]
    pub fn resident_mode_slot(&self,id:u8) -> i32 { pager::resident_mode_slot(id as u32) }
    #[cfg(k6_logical_resident)]
    pub fn resident_mode_load(&self,id:u8,slot:i32,cap:usize,info:&mut crate::vfo_mode_runtime::ResidentInfo) -> i32 {
        pager::resident_mode_load(id as u32,slot,cap,info)
    }''')
# Any live request may change SPI, load arena code or run an alternate stack.
# Stop before dispatch, rather than after the memory may already be overwritten.
edit('main.rs','Some(cps::HostHandshake::LiveV2) => cps::live::dispatch_v2(&mut app, &mut cp.SYST),',
'''Some(cps::HostHandshake::LiveV2) => {
                #[cfg(k6_logical_resident)]
                resident_probe.stop();
                cps::live::dispatch_v2(&mut app, &mut cp.SYST);
            }''')
edit('main.rs','            Some(cps::HostHandshake::Live(req)) => {\n                cps::live::dispatch',
'''            Some(cps::HostHandshake::Live(req)) => {
                #[cfg(k6_logical_resident)]
                resident_probe.stop();
                cps::live::dispatch''')
edit('main.rs','        resident_probe.tick(&app);','        resident_probe.tick(&app, due.every_100ms);')
p=src.parent/'build.rs';s=p.read_text();check='    println!("cargo:rustc-check-cfg=cfg(k6_logical_resident)");'
if check not in s:p.write_text(s.replace('fn main() {','fn main() {\n'+check,1))

(src/'vfo_mode_runtime.rs').write_text((Path(__file__).parent/'logical-resident-runtime.rs').read_text())

# The logical runtime owns any RX profile restoration. On serial/cable/
# foreground handoff it must restore mute before another arena user executes.
main=src/'main.rs'
mt=main.read_text()
if mt.count('resident_probe.stop();') != 5:
    raise SystemExit('logical resident: expected 5 cable/serial/foreground handoffs')
mt=mt.replace('resident_probe.stop();','resident_probe.stop(&mut app,&mut cp.SYST);')
if mt.count('resident_probe.tick(&app, due.every_100ms);') != 1:
    raise SystemExit('logical resident: wrong native tick anchor')
mt=mt.replace('resident_probe.tick(&app, due.every_100ms);',
              'resident_probe.tick(&mut app,&mut cp.SYST,due.every_100ms);')
main.write_text(mt)

import os
if os.getenv('K6_ANALOG_RX','0')=='1':
    # Historical IDs 1=AM and 2=USB stay unchanged on wire. The app
    # preserves them as unavailable logical modes until an authenticated
    # v2 provider explicitly authorizes RX; actual chip control is native.
    edit('app/convert.rs','        1 => Modulation::Am,','        1 => Modulation::Unavailable(1),')
    edit('app/convert.rs','        2 => Modulation::Usb,','        2 => Modulation::Unavailable(2),')
    edit('app/side_ops.rs','        Modulation::Fm => Modulation::Am,',
         '        Modulation::Fm => Modulation::Unavailable(1),')
    edit('app/side_ops.rs','        Modulation::Unavailable(_) ='+'>'+' Modulation::Fm,',
         '''        Modulation::Unavailable(1) => Modulation::Unavailable(2),
        Modulation::Unavailable(2) => Modulation::Cw,
        Modulation::Unavailable(_) => Modulation::Fm,''')
    # The native host is the sole RF register owner. This method is called
    # after the descriptor's expected profile and envelope are validated,
    # and from STOP to force unavailable-mode silence.
    edit('app/mod.rs','    master: usize,','    #[cfg(k6_analog_rx)]\n    analog_ready: u8,\n    master: usize,')
    edit('app/mod.rs','            master: 0,','            #[cfg(k6_analog_rx)]\n            analog_ready: 0,\n            master: 0,')
    edit('app/mod.rs','    pub fn resident_mode_slot(&self,id:u8) -> i32 {',
'''    pub fn resident_mode_slot(&self,id:u8) -> i32 {''')
    edit('app/mod.rs','    pub fn resident_mode_load(&self,id:u8,slot:i32,cap:usize,info:&mut crate::vfo_mode_runtime::ResidentInfo) -> i32 {',
'''    #[cfg(k6_analog_rx)]
    pub fn analog_rx_profile(&mut self,syst:&mut SYST,profile:u8) {
        let wanted=self.sides[self.watching].cfg.modulation;
        let actual=match (wanted,profile) {
            (Modulation::Unavailable(1),1) => Modulation::Am,
            (Modulation::Unavailable(2),2) => Modulation::Usb,
            _ => wanted,
        };
        self.analog_ready=if actual==Modulation::Am {1} else if actual==Modulation::Usb {2} else {0};
        self.radio.set_modulation(actual);
        if !self.transmitting && !self.cw_key_down() { self.radio.enter_rx(syst); }
    }
    #[cfg(k6_analog_rx)]
    pub fn analog_mode_active(&self,side:usize,id:u8) -> bool {
        side==self.watching && self.analog_ready==id
    }
    #[cfg(k6_logical_resident)]
    pub fn resident_mode_load(&self,id:u8,slot:i32,cap:usize,info:&mut crate::vfo_mode_runtime::ResidentInfo) -> i32 {''')
    edit('ui/standby.rs','        Modulation::Unavailable(_) => "N/A",',
'''        #[cfg(k6_analog_rx)]
        Modulation::Unavailable(1) if app.analog_mode_active(i,1) => "AM",
        #[cfg(k6_analog_rx)]
        Modulation::Unavailable(2) if app.analog_mode_active(i,2) => "USB",
        Modulation::Unavailable(_) => "N/A",''')
    # Preserve scan order but never park on an unavailable AM/USB provider.
    edit('app/scan.rs','        if ch.scan_add() && !(ch.decoder_code & 0xFFFF_FF00 == 0xBF6D_0000 && ch.decoder_code as u8 > 4) {',
'''        if ch.scan_add()
            && !(ch.decoder_code & 0xFFFF_FF00 == 0xBF6D_0000 && ch.decoder_code as u8 > 4)
            // Analog RX providers are not yet qualified for scan dwell
            // scheduling. Skip both even when installed; keep the memory.
            && !(ch.decoder_code & 0xFFFF_FF00 == 0xBF6D_0000
                 && (ch.decoder_code as u8 == 1 || ch.decoder_code as u8 == 2)) {''')
    p=src.parent/'build.rs';s=p.read_text()
    check='    println!("cargo:rustc-check-cfg=cfg(k6_analog_rx)");'
    if check not in s:p.write_text(s.replace('fn main() {','fn main() {\n'+check,1))
