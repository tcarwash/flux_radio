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
    edit('app/convert.rs','        3 => Modulation::Cw,','        3 => Modulation::Unavailable(3),')
    edit('app/side_ops.rs','        Modulation::Fm => Modulation::Am,',
         '        Modulation::Fm => Modulation::Unavailable(1),')
    edit('app/side_ops.rs','        Modulation::Unavailable(_) ='+'>'+' Modulation::Fm,',
         '''        Modulation::Unavailable(1) => Modulation::Unavailable(2),
        Modulation::Unavailable(2) => Modulation::Unavailable(3),
        Modulation::Unavailable(3) => Modulation::Cwf,
        Modulation::Unavailable(_) => Modulation::Fm,''')
    # The native host is the sole RF register owner. This method is called
    # after the descriptor's expected profile and envelope are validated,
    # and from STOP to force unavailable-mode silence.
    edit('app/mod.rs','    master: usize,','    #[cfg(k6_analog_cw_tx)]\n    analog_tx_ready: bool,\n    #[cfg(k6_analog_rx)]\n    analog_ready: u8,\n    master: usize,')
    edit('app/mod.rs','            master: 0,','            #[cfg(k6_analog_cw_tx)]\n            analog_tx_ready: false,\n            #[cfg(k6_analog_rx)]\n            analog_ready: 0,\n            master: 0,')
    edit('app/mod.rs','    pub fn resident_mode_slot(&self,id:u8) -> i32 {',
'''    pub fn resident_mode_slot(&self,id:u8) -> i32 {''')
    edit('app/mod.rs','    pub fn resident_mode_load(&self,id:u8,slot:i32,cap:usize,info:&mut crate::vfo_mode_runtime::ResidentInfo) -> i32 {',
'''    #[cfg(k6_analog_rx)]
    pub fn analog_rx_profile(&mut self,syst:&mut SYST,profile:u8) {
        let wanted=self.sides[self.watching].cfg.modulation;
        let actual=match (wanted,profile) {
            (Modulation::Unavailable(1),1) => Modulation::Am,
            (Modulation::Unavailable(2),2) => Modulation::Usb,
            (Modulation::Unavailable(3),3) => Modulation::Cw,
            _ => wanted,
        };
        self.analog_ready=match actual {Modulation::Am=>1,Modulation::Usb=>2,Modulation::Cw=>3,_=>0};
        #[cfg(k6_analog_cw_tx)]
        if self.analog_ready!=3 {self.analog_tx_ready=false;}
        self.radio.set_modulation(actual);
        if !self.transmitting && !self.cw_key_down() { self.radio.enter_rx(syst); }
    }
    #[cfg(k6_analog_rx)]
    pub fn analog_mode_active(&self,side:usize,id:u8) -> bool {
        side==self.watching && self.analog_ready==id
    }
    #[cfg(k6_analog_cw_tx)]
    pub fn analog_cw_tx_allowed(&self)->bool {
        self.analog_tx_ready && self.analog_ready==3 && self.watching==self.master
            && matches!(self.sides[self.master].cfg.modulation,Modulation::Unavailable(3))
            && self.mode==Mode::Standby && !self.settings.tx_forbid
            && !(self.settings.busy_lock && self.radio.rssi_open())
    }
    #[cfg(k6_analog_cw_tx)]
    pub fn analog_cw_tx_permit(&mut self,allowed:bool) {
        self.analog_tx_ready=allowed && self.analog_ready==3;
    }
    #[cfg(k6_analog_cw_tx)]
    pub fn analog_cw_tx_busy(&self)->bool {
        self.cw_key_down || self.cw_tx_active
    }
    #[cfg(k6_analog_cw_tx)]
    pub fn abort_analog_cw_tx(&mut self,syst:&mut SYST) {
        // Provider removal or a serial/arena handoff must always remove RF.
        if self.cw_tx_active || self.cw_key_down || self.cw_hang_ticks!=0 {
            self.radio.enter_rx(syst);
            self.cw_tx_active=false;
            self.cw_key_down=false;
            self.cw_hang_ticks=0;
            self.tx_prohibited=true;
        }
    }
    #[cfg(k6_logical_resident)]
    pub fn resident_mode_load(&self,id:u8,slot:i32,cap:usize,info:&mut crate::vfo_mode_runtime::ResidentInfo) -> i32 {''')
    edit('ui/standby.rs','        Modulation::Unavailable(_) => "N/A",',
'''        #[cfg(k6_analog_rx)]
        Modulation::Unavailable(1) if app.analog_mode_active(i,1) => "AM",
        #[cfg(k6_analog_rx)]
        Modulation::Unavailable(2) if app.analog_mode_active(i,2) => "USB",
        #[cfg(k6_analog_rx)]
        Modulation::Unavailable(3) if app.analog_mode_active(i,3) => "CW",
        Modulation::Unavailable(_) => "N/A",''')
    # Preserve scan order but never park on unqualified AM/USB/CW providers.
    edit('app/scan.rs','        if ch.scan_add() && !(ch.decoder_code & 0xFFFF_FF00 == 0xBF6D_0000 && ch.decoder_code as u8 > 4) {',
'''        if ch.scan_add()
            && !(ch.decoder_code & 0xFFFF_FF00 == 0xBF6D_0000 && ch.decoder_code as u8 > 4)
            // Analog receive providers are not yet qualified for scan dwell
            // scheduling. Skip both even when installed; keep the memory.
            && !(ch.decoder_code & 0xFFFF_FF00 == 0xBF6D_0000
                 && (1..=3).contains(&(ch.decoder_code as u8))) {''')
    p=src.parent/'build.rs';s=p.read_text()
    check='    println!("cargo:rustc-check-cfg=cfg(k6_analog_rx)");'
    if check not in s:p.write_text(s.replace('fn main() {','fn main() {\n'+check,1))

if os.getenv('K6_ANALOG_CW_TX','0')=='1':
    # TX authorization is a native host decision. A provider never gets
    # register write, PA, PTT, or watchdog controls.
    edit('app/tx.rs',
         '    if pressed && matches!(app.sides[app.master].cfg.modulation, crate::device::radio::Modulation::Unavailable(_)) { app.tx_prohibited = true; return; }',
         '''    if pressed && matches!(app.sides[app.master].cfg.modulation, crate::device::radio::Modulation::Unavailable(_))
        && !app.analog_cw_tx_allowed() { app.tx_prohibited = true; return; }''')
    edit('app/tx.rs',
         '    if down && matches!(app.sides[app.master].cfg.modulation, crate::device::radio::Modulation::Unavailable(_)) { app.tx_prohibited = true; return; }',
         '''    if down && matches!(app.sides[app.master].cfg.modulation, crate::device::radio::Modulation::Unavailable(_))
        && !app.analog_cw_tx_allowed() { app.tx_prohibited = true; return; }''')
    edit('app/tx.rs',
         '''        crate::device::radio::Modulation::Cw | crate::device::radio::Modulation::Cwf
    ) {''',
         '''        crate::device::radio::Modulation::Cw | crate::device::radio::Modulation::Cwf
            | crate::device::radio::Modulation::Unavailable(3)
    ) {''')
    edit('app/tx.rs',
         '    let is_cw = app.sides[app.master].cfg.modulation == Modulation::Cw;',
         '''    let is_cw = matches!(app.sides[app.master].cfg.modulation,
        Modulation::Cw | Modulation::Unavailable(3));''')
    # When (and only when) the provider is still active, the existing
    # keyed-CW hardware driver gets physical Modulation::Cw.
    edit('app/tx.rs',
         '''                app.watching = app.master;
                let s = &app.sides[app.master];''',
         '''                app.watching = app.master;
                let cw_provider_ready=app.analog_cw_tx_allowed();
                let s = &app.sides[app.master];''')
    edit('app/tx.rs',
         '''                app.radio.set_modulation(s.cfg.modulation);
                reload_pa_calibration(app, tx_freq_hz, power);''',
         '''                app.radio.set_modulation(
                    if cw_provider_ready { Modulation::Cw } else {s.cfg.modulation});
                reload_pa_calibration(app, tx_freq_hz, power);''')
    edit('app/mod.rs',
         '    #[cfg(k6_analog_cw_tx)]\n    analog_tx_ready: bool,',
         '    #[cfg(k6_analog_cw_tx)]\n    analog_tx_ready: bool,\n    #[cfg(k6_analog_cw_tx)]\n    analog_cw_rearm_needed: bool,')
    edit('app/mod.rs',
         '            #[cfg(k6_analog_cw_tx)]\n            analog_tx_ready: false,',
         '            #[cfg(k6_analog_cw_tx)]\n            analog_tx_ready: false,\n            #[cfg(k6_analog_cw_tx)]\n            analog_cw_rearm_needed: false,')
    edit('app/mod.rs',
         'self.analog_tx_ready && self.analog_ready==3 && self.watching==self.master',
         'self.analog_tx_ready && !self.analog_cw_rearm_needed && self.analog_ready==3 && self.watching==self.master')
    edit('app/mod.rs',
         '    pub fn analog_cw_tx_busy(&self)->bool {',
         '''    pub fn analog_cw_release_seen(&mut self) {
        // A PTT release edge is required after an involuntary provider stop.
        self.analog_cw_rearm_needed=false;
    }
    #[cfg(k6_analog_cw_tx)]
    pub fn analog_cw_tx_busy(&self)->bool {''')
    edit('app/mod.rs',
         '''            self.cw_hang_ticks=0;
            self.tx_prohibited=true;''',
         '''            self.cw_hang_ticks=0;
            self.tx_prohibited=true;
            self.analog_cw_rearm_needed=true;''')
    edit('app/tx.rs',
         '''    let down = app.radio.ptt_asserted();
    if down != app.cw_key_down {''',
         '''    let down = app.radio.ptt_asserted();
    if !down {app.analog_cw_release_seen();}
    if down != app.cw_key_down {''')
    # While a Morse key is held or the keyed carrier is in its BK-IN hang,
    # dual-watch and VFO retune must not steal or reprogram the RF path.
    edit('app/mod.rs',
         '        if !self.dual_standby || self.mode != Mode::Standby || self.transmitting {',
         '        if !self.dual_standby || self.mode != Mode::Standby || self.is_transmitting() || self.cw_key_down {')
    edit('app/side_ops.rs',
         '    if !app.transmitting {\n        app.radio.enter_rx(syst);',
         '    if !app.is_transmitting() && !app.cw_key_down() {\n        app.radio.enter_rx(syst);')
    # Host PTT poll must use the CW key edge path, never the voice PTT path.
    edit('main.rs',
         '''                Modulation::Cw | Modulation::Cwf
            ) {''',
         '''                Modulation::Cw | Modulation::Cwf | Modulation::Unavailable(3)
            ) {''')
    p=src.parent/'build.rs';s=p.read_text()
    check='    println!("cargo:rustc-check-cfg=cfg(k6_analog_cw_tx)");'
    if check not in s:p.write_text(s.replace('fn main() {','fn main() {\n'+check,1))
