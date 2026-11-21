#!/usr/bin/env python3
"""MCU-only sidetone for native CW; leave the RF tone path untouched."""
from pathlib import Path
here=Path(__file__).parent
root=here/'build/aura-fd6818b-port/src'
(root/'hal/cw_local_tone.rs').write_text((here/'cw-local-tone.rs').read_text())
def edit(path,old,new,marker=None):
    p=root/path;s=p.read_text()
    if (marker or new) in s:return
    if s.count(old)!=1:raise SystemExit(f'{path}: bad sidetone anchor: {old!r}')
    p.write_text(s.replace(old,new,1))
p=root/'hal/mod.rs';s=p.read_text()
if 'pub mod cw_local_tone;' not in s:
    p.write_text(s+'\n#[cfg(all(k6_clean_cw,feature = "fd6818b"))]\npub mod cw_local_tone;\n')
a='    pub fn cw_carrier_off(&mut self, syst: &mut SYST) {'
edit('device/radio.rs',a,'''    #[cfg(k6_clean_cw)]
    pub fn cw_local_prepare(&mut self, syst: &mut SYST) -> bool {
        if crate::hal::cw_local_tone::active() {return true;}
        if !crate::hal::cw_local_tone::start() {return false;}
        crate::hal::delay::ms(syst,30);
        self.set_speaker(true);
        true
    }

    #[cfg(k6_clean_cw)]
    pub fn cw_local_key(&mut self, on:bool) {
        crate::hal::cw_local_tone::key(on);
    }

    #[cfg(k6_clean_cw)]
    pub fn cw_local_end(&mut self) {
        if crate::hal::cw_local_tone::active() {
            self.set_speaker(false);
            crate::hal::cw_local_tone::stop();
        }
    }

'''+a, 'pub fn cw_local_prepare(')
a='    pub fn enter_rx(&mut self, syst: &mut SYST) {\n        self.fd6818.idle(syst);\n        self.fd6818.pa_off(syst);'
edit('device/radio.rs',a,a+'\n        #[cfg(k6_clean_cw)]\n        self.cw_local_end();')
a='    pub fn rf_off(&mut self, syst: &mut SYST) {\n        self.fd6818.rf_off(syst);'
edit('device/radio.rs',a,a+'\n        #[cfg(k6_clean_cw)]\n        self.cw_local_end();')
# Manual CW uses the independent tone only during the transmitted mark.
# Do not change its existing PA sequencing until the sidetone has been measured.
a='''            if is_cw {
                app.radio.cw_carrier_on(syst);
            }'''
edit('app/tx.rs',a,'''            if is_cw {
                #[cfg(k6_clean_cw)]
                {
                    app.radio.cw_local_prepare(syst);
                    if app.radio.ptt_asserted() {
                        app.radio.cw_local_key(true);
                        app.radio.cw_carrier_on(syst);
                    }
                }
                #[cfg(not(k6_clean_cw))]
                app.radio.cw_carrier_on(syst);
            }''')
a='''                app.radio.cw_carrier_off(syst);
                if !cfg!(k6_clean_cw) { app.radio.cw_key_off(syst); }'''
edit('app/tx.rs',a,'''                app.radio.cw_carrier_off(syst);
                #[cfg(k6_clean_cw)]
                app.radio.cw_local_key(false);
                if !cfg!(k6_clean_cw) { app.radio.cw_key_off(syst); }''')
# Profile 5: identical timing and APC progression to measured profile 4,
# plus MCU-local audio. Require the timer to have been acquired.
edit('app/mod.rs','2 | 3 | 4 => factory,','2 | 3 | 4 | 5 => factory,')
edit('app/mod.rs','let fall_start = if profile==4','let fall_start = if profile>=4')
a='''        let mut aborted=false;
        self.radio.cw_carrier_off(syst);'''
edit('app/mod.rs',a,a+'''
        if profile==5 && !self.radio.cw_local_prepare(syst) {
            self.radio.enter_rx(syst);self.radio.rf_off(syst);return -10;
        }''')
a='''                let start=uptime::now();
                let duration='''
edit('app/mod.rs',a,'''                let start=uptime::now();
                if profile==5 {self.radio.cw_local_key(true);}
                let duration=''')
a='''                self.radio.cw_carrier_off(syst);
                self.radio.fd6818.set_pa_calibration(target);'''
edit('app/mod.rs',a,'''                self.radio.cw_carrier_off(syst);
                if profile==5 {self.radio.cw_local_key(false);}
                self.radio.fd6818.set_pa_calibration(target);''')

# In the original break-in path, register PA_OFF_VALUE silences the nominal PA
# but does not independently guarantee RF silence. Physical bench tests found
# a strong carrier with PA off. Drop the RFIC completely out of TX on key-up.
# This intentionally disables CW/CWF semi/full hang in clean-CW bench images,
# pending independent RF key-edge measurements. The check must precede the
# Standby-mode guard: a changed UI mode must not leave the transmitter keyed.
a='''    use crate::device::radio::Modulation;

    if app.mode != Mode::Standby {'''
edit('app/tx.rs',a,'''    use crate::device::radio::Modulation;

    // IMMEDIATE_CW_KEYUP_RF_CUTOFF: do not rely on PA-off during break-in hang.
    #[cfg(k6_clean_cw)]
    if !down && app.cw_tx_active {
        // This is the highest priority CW event, including if the UI left standby.
        app.radio.cw_carrier_off(syst);
        if app.sides[app.master].cfg.modulation == Modulation::Cwf {
            app.radio.keyed_tone_off(syst);
        } else {
            app.radio.cw_local_key(false);
        }
        app.radio.enter_rx(syst); // RFIC idle + TX band pins off + watchdog disarmed
        app.cw_tx_active = false;
        app.cw_key_down = false;
        app.cw_hang_ticks = 0;
        return;
    }

    if app.mode != Mode::Standby {''', 'IMMEDIATE_CW_KEYUP_RF_CUTOFF')

# LOW_ONLY_CW_FALL_SHAPING: first A/B trial against the 2026-11-20
# 146.560 MHz RTL-SDR low-power IQ baseline. Leave key-down exactly intact.
# Limit PA target changes to the observed frequency and menu Low power, to
# avoid the known Medium instability. On release, always enter RX, even when
# the UI has already switched modes. Hard RF cutoff stays the fallback.
a='    pub fn pa_off(&mut self, syst: &mut SYST) {'
edit('drivers/fd6818b.rs',a,'''    /// Experimental APC descent on Low-power CW, calibrated for this band.
    /// The caller MUST immediately enter RX regardless of outcome.
    #[cfg(k6_clean_cw)]
    pub fn cw_fall_apc_step(&mut self, syst: &mut SYST, fifths: u16) {
        let driver_gain = if self.band_uhf { PA_GAIN_UHF } else { PA_GAIN_VHF };
        let target = (u16::from(self.pa_target) * fifths / 5).max(1);
        self.write_reg(syst, REG_PA, (target << 8) | driver_gain);
    }

'''+a,'pub fn cw_fall_apc_step(')
a='    pub fn cw_carrier_on(&mut self, syst: &mut SYST) {'
edit('device/radio.rs',a,'''    /// A/B trial: only menu Low power at 146.560 MHz has a recorded baseline.
    /// On all other modes, powers or bands, immediately cut PA without a ramp.
    #[cfg(k6_clean_cw)]
    pub fn cw_carrier_off_shaped_low(&mut self, syst: &mut SYST) {
        if self.cfg.modulation != Modulation::Cw ||
            self.cfg.power != Power::Low ||
            self.cfg.tx_freq_hz != 146_560_000 ||
            board::power_switch_off(self.gpioa) {
            self.fd6818.pa_off(syst);
            return;
        }
        // Descend over four bounded 1 ms steps. Do not stay in TX for the
        // BK-IN hang; the caller ALWAYS enters RX immediately afterward.
        for fifths in [4u16, 3, 2, 1] {
            if board::power_switch_off(self.gpioa) { break; }
            self.fd6818.cw_fall_apc_step(syst, fifths);
            crate::hal::delay::us(syst, 1000);
        }
        self.fd6818.pa_off(syst);
    }

'''+a,'pub fn cw_carrier_off_shaped_low(')
a='''        app.radio.cw_carrier_off(syst);
        if app.sides[app.master].cfg.modulation == Modulation::Cwf {'''
edit('app/tx.rs',a,'''        if app.sides[app.master].cfg.modulation == Modulation::Cw {
            app.radio.cw_local_key(false);
            app.radio.cw_carrier_off_shaped_low(syst);
        } else {
            app.radio.cw_carrier_off(syst);
        }
        if app.sides[app.master].cfg.modulation == Modulation::Cwf {''', 'app.radio.cw_carrier_off_shaped_low(syst);')
