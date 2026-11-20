#!/usr/bin/env python3
"""Opt-in FD6818B true CW experiment; CWF retains the existing tone path."""
from pathlib import Path
root=Path(__file__).parent/'build/aura-fd6818b-port/src'
p=root/'drivers/fd6818b.rs'
s=p.read_text()
anchor='    pub fn tx_on(&mut self, syst: &mut SYST) {'
insert='''    /// Pure CW: oscillator and mic ADC off; keep the TX PLL running.
    #[cfg(k6_clean_cw)]
    pub fn cw_prepare(&mut self, syst: &mut SYST) {
        self.pa_off(syst);
        self.set_subaudio_tx(syst, SubAudio::None);
        self.set_scramble(syst, 0);
        self.write_reg(syst, REG_TONE_FREQ, 0);
        self.write_reg(syst, REG_TONE_GAIN, 0);
        self.tone_active = false;
        self.write_reg(syst, REG_STATE, self.state_on_prefix());
        self.write_reg(syst, REG_STATE, STATE_TX_ON & !(1 << 2));
    }

'''
if insert not in s:
    assert s.count(anchor)==1
    p.write_text(s.replace(anchor,insert+anchor))
p=root/'device/radio.rs';s=p.read_text()
a=s.index('    pub fn enter_tx_keyed(')
b=s.index('    #[allow(clippy::too_many_arguments)]',a)
old='''        self.fd6818.set_scramble(syst, self.scramble_level);
        self.fd6818.tx_on(syst);
        self.fd6818.pa_enable(syst, self.cfg.power);'''
new='''        // True CW must never start the RF tone generator or enable the PA
        // before the synthesizer and band path have settled.
        #[cfg(k6_clean_cw)]
        let clean_cw = self.cfg.modulation == Modulation::Cw;
        #[cfg(not(k6_clean_cw))]
        let clean_cw = false;
        self.fd6818.set_scramble(syst, self.scramble_level);
        if clean_cw {
            #[cfg(k6_clean_cw)]
            self.fd6818.cw_prepare(syst);
        } else {
            self.fd6818.tx_on(syst);
            self.fd6818.pa_enable(syst, self.cfg.power);
        }'''
part=s[a:b]
if new not in part:
    assert part.count(old)==1
    part=part.replace(old,new)
    part=part.replace('        self.fd6818.set_tx_led(syst, true);','        if clean_cw { crate::hal::delay::ms(syst, 15); }\n        self.fd6818.set_tx_led(syst, true);',1)
    s=s[:a]+part+s[b:]
# The local operator can abort even when the UI scheduler is blocked.
if "pub fn cw_abort_requested(" not in s:
    anchor="    pub fn cw_carrier_off(&mut self, syst: &mut SYST) {"
    assert s.count(anchor)==1
    s=s.replace(anchor, """    #[cfg(k6_clean_cw)]
    pub fn cw_abort_requested(&self) -> bool {
        self.ptt_asserted() || board::power_switch_off(self.gpioa)
    }

"""+anchor,1)
p.write_text(s)
p=root/'app/tx.rs';s=p.read_text()
old='''            let want_tx = app.settings.bk_in != 0;'''
new='''            let want_tx = app.settings.bk_in != 0
                && (!cfg!(k6_clean_cw) || !is_cw ||
                    (!app.settings.tx_forbid && !(app.settings.busy_lock && app.radio.rssi_open())));'''
if new not in s:
    assert s.count(old)==1
    s=s.replace(old,new,1)
old='''            app.radio.keyed_tone_on(syst, CW_SIDETONE_HZ_DIV_10);
            if is_cw {'''
new='''            // Leave the RF oscillator alone for true CW. Local sidetone is
            // intentionally absent during TX in this first experiment.
            if !cfg!(k6_clean_cw) || !is_cw {
                app.radio.keyed_tone_on(syst, CW_SIDETONE_HZ_DIV_10);
            }
            if is_cw {'''
if new not in s:
    assert s.count(old)==1
    s=s.replace(old,new,1)
old='''                app.radio.cw_key_off(syst);'''
new='''                if !cfg!(k6_clean_cw) { app.radio.cw_key_off(syst); }'''
if new not in s:
    assert s.count(old)==1
    s=s.replace(old,new,1)
p.write_text(s)
p=root/'app/mod.rs';s=p.read_text()
marker='    // Flux clean CW bounded sender.'
if marker not in s:
    anchor='    pub fn radio_mut(&mut self) -> &mut Radio {'
    # Insert outside the existing function's attributes.
    a=s.index(anchor)
    s += '''
impl App {
    #[cfg(all(k6_clean_cw,k6_el_power))]
    pub(crate) fn clean_cw_status(&self) -> [u8;4] {
        [self.settings.tx_forbid as u8,self.radio.ptt_asserted() as u8,
         crate::hal::txdog::ready() as u8,self.settings.band_lock]
    }
    // Flux clean CW bounded sender.
    #[cfg(all(k6_clean_cw,k6_el_power))]
    pub(crate) fn serial_clean_cw(&mut self, syst: &mut SYST, hz: u32, wpm: u8, text: &[u8], profile: u8) -> i32 {
        use crate::hal::{delay,txdog,uptime};
        const MORSE: &[u8] = b"~~ETIANMSURWDKGOHVF~L~PJBXCYZQ~~54~3~~~2~~+~~~~16=/~~~~~7~~~8~90";
        if hz != 433_500_000 || !(12..=30).contains(&wpm) || text.is_empty() || text.len()>24 {return -1;}
        if self.settings.tx_forbid {return -6;}
        if self.radio.cw_abort_requested() {return -7;}
        if self.settings.busy_lock {return -9;} // cable mode has no trustworthy RX busy indication
        if !txdog::ready() {return -8;}
        let unit=1200 / wpm as u32;
        let mut units=0u32;
        let mut codes=[0u8;24];
        for (i,&c) in text.iter().enumerate() {
            if c==b' ' {
                if i==0 || i+1==text.len() || text[i-1]==b' ' {return -2;}
                units+=4;continue;
            }
            let Some(code)=MORSE.iter().position(|&x| x==c && x!=b'~') else {return -2;};
            if code<2 {return -2;}
            codes[i]=code as u8;
            let mut bit=1usize;
            while bit<=code/2 {bit<<=1;}
            bit>>=1;
            while bit!=0 {units+=if code&bit!=0 {3}else{1};units+=if bit==1 {3}else{1};bit>>=1;}
        }
        if units*unit>6000 {return -2;}
        let Some(factory)=self.storage.read_pa_calibration(hz,Power::Low) else {return -3;};
        if factory==0 || factory==255 {return -3;}
        // Three named bench profiles, never arbitrary PA register writes.
        let el=((factory as u16*7)/16) as u8;
        let target=match profile {
            0 => el.min(76),
            1 => el,
            2 | 3 | 4 => factory,
            _ => return -3,
        };
        if target==0 {return -3;}
        self.radio.set_tx_allowed(BandLock::from_u8(self.settings.band_lock).tx_ranges());
        self.radio.set_frequency(hz);
        self.radio.set_tx_frequency(hz);
        self.radio.set_power(if profile>=2 {Power::Low} else {Power::ExtraLow});
        self.radio.set_modulation(Modulation::Cw);
        self.radio.fd6818.set_pa_calibration(target);
        if !self.radio.enter_tx_keyed(syst) {
            self.radio.enter_rx(syst);self.radio.rf_off(syst);return -4;
        }
        txdog::limit(units*unit+500);
        let mut aborted=false;
        self.radio.cw_carrier_off(syst);
        // A short raised-step experiment, no intermediate APC dwell >1 ms.
        // Use the free-running 100 us timer for overall element/gap cadence.
        let wait = |radio: &Radio, start: u16, ticks: u16| -> bool {
            while uptime::now().wrapping_sub(start)<ticks {
                if radio.cw_abort_requested() {return false;}
            }
            !radio.cw_abort_requested()
        };
        'message: for &code in &codes[..text.len()] {
            if code==0 {
                if !wait(&self.radio,uptime::now(),(4*unit*10) as u16) {aborted=true;break;}
                continue;
            }
            let mut bit=1u8;
            while bit<=code/2 {bit<<=1;}
            bit>>=1;
            while bit!=0 {
                if self.radio.cw_abort_requested() {aborted=true;break 'message;}
                let start=uptime::now();
                let duration=if code&bit!=0 {3*unit}else{unit};
                let gap=if bit==1 {3*unit}else{unit};
                if profile>=3 {
                    for step in [1u16,2,3,4,5] {
                        if self.radio.cw_abort_requested() {aborted=true;break 'message;}
                        self.radio.fd6818.set_pa_calibration((u16::from(target)*step/5) as u8);
                        self.radio.cw_carrier_on(syst);
                        if step<5 {delay::us(syst,500);}
                    }
                    // Profile 4 compensates the measured ~9 ms RF crossing delay.
                    let fall_start = if profile==4 {duration+5} else {duration-4};
                    if !wait(&self.radio,start,(fall_start*10) as u16) {aborted=true;break 'message;}
                    for step in [4u16,3,2,1] {
                        if self.radio.cw_abort_requested() {aborted=true;break 'message;}
                        self.radio.fd6818.set_pa_calibration((u16::from(target)*step/5) as u8);
                        self.radio.cw_carrier_on(syst);
                        delay::us(syst,500);
                    }
                } else {
                    self.radio.cw_carrier_on(syst);
                    if !wait(&self.radio,start,(duration*10) as u16) {aborted=true;break 'message;}
                }
                self.radio.cw_carrier_off(syst);
                self.radio.fd6818.set_pa_calibration(target);
                if !wait(&self.radio,start,((duration+gap)*10) as u16) {aborted=true;break 'message;}
                bit>>=1;
            }
        }
        self.radio.cw_carrier_off(syst);
        self.radio.fd6818.set_pa_calibration(target);
        self.radio.enter_rx(syst);
        self.radio.rf_off(syst);
        if aborted {-5} else {target as i32}
    }
}
'''
    p.write_text(s)
p=root/'cps/mod.rs';s=p.read_text()
marker='            // Flux clean CW command (never retry on timeout).'
if marker not in s:
    anchor='            CMD_CABLE_INFO => {'
    assert s.count(anchor)==1
    s=s.replace(anchor,'''            // Flux clean CW command (never retry on timeout).
            #[cfg(all(k6_clean_cw,k6_el_power))]
            0x7c if f.addr==1 && f.len==0 => {
                cable_send(0x7c,1,&app.clean_cw_status());
            }
            #[cfg(all(k6_clean_cw,k6_el_power))]
            0x7c if f.addr==2 && f.len==0 => {
                let vals=crate::hal::txdog::install_status();
                let mut out=[0u8;20];
                for (i,v) in vals.iter().enumerate(){out[i*4..i*4+4].copy_from_slice(&v.to_le_bytes());}
                cable_send(0x7c,2,&out);
            }
            #[cfg(all(k6_clean_cw,k6_el_power))]
            0x7c if f.addr==3 && (7..=30).contains(&f.len) => {
                let hz=u32::from_le_bytes([f.data[0],f.data[1],f.data[2],f.data[3]]);
                let result=app.serial_clean_cw(syst,hz,f.data[4],&f.data[6..f.len],f.data[5]);
                cable_send(0x7c,3,&result.to_le_bytes());
                syst.set_reload(SYSCLK_HZ/1000-1);syst.clear_current();syst.enable_counter();
            }
            #[cfg(all(k6_clean_cw,k6_el_power))]
            0x7c if f.addr==0 && (6..=29).contains(&f.len) => {
                let hz=u32::from_le_bytes([f.data[0],f.data[1],f.data[2],f.data[3]]);
                let result=app.serial_clean_cw(syst,hz,f.data[4],&f.data[5..f.len],0);
                cable_send(0x7c,0,&result.to_le_bytes());
                syst.set_reload(SYSCLK_HZ/1000-1);syst.clear_current();syst.enable_counter();
            }
'''+anchor,1)
    p.write_text(s)
