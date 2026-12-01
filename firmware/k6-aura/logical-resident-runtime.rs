// Experimental RX metadata runtime. The host keeps the RF path muted and TX
// unavailable. One authenticated resident image owns the lower arena at a time.
const STACK_RESERVE: usize = 4096;
const GUARD: u32 = 0x56464f47;
#[repr(C)]
struct Dispatcher { callback: usize, state: *mut u32 }
#[repr(C)]
#[derive(Default)]
pub struct ResidentInfo {
    pub state_bytes: u16, pub callback: u16, pub state_offset: u16,
    pub id: u8, pub label: [u8; 8], pub rx_profile: u8, pub tx_profile: u8,
}
extern "C" {
    fn vm_dispatch(d: *mut Dispatcher, cb: usize, state: *mut u32) -> i32;
    fn vm_event(d: *mut Dispatcher, event: u32, value: u32) -> i32;
}
pub struct Runtime {
    dispatcher: Dispatcher,
    failed: bool,
    id: u8,
    slot: i32,
    side: usize,
    freq: u32,
    analog_active: bool,
    #[cfg(k6_analog_cw_tx)]
    tx_capable: bool,
}
impl Runtime {
    pub const fn new() -> Self {
        Self { dispatcher: Dispatcher {callback:0,state:core::ptr::null_mut()},
            failed:false,id:0,slot:-1,side:0,freq:0,analog_active:false,
            #[cfg(k6_analog_cw_tx)]
            tx_capable:false,
}
    }
    fn guard() -> *mut u32 {
        unsafe { crate::hal::arena::base().add(crate::hal::arena::ARENA_BYTES-STACK_RESERVE-4).cast() }
    }
    // Invalid guard is a sticky fault: never branch into damaged code.
    fn check_guard(&mut self) {
        if self.dispatcher.callback != 0 && unsafe {core::ptr::read_volatile(Self::guard())} != GUARD {
            self.dispatcher.callback=0;
            self.dispatcher.state=core::ptr::null_mut();
            self.failed=true;
        }
    }
    pub fn stop(&mut self, app:&mut crate::app::App, syst:&mut cortex_m::peripheral::SYST) {
        self.check_guard();
        // The PA must be off *before* calling potentially faulty module
        // STOP code: an uncooperative callback cannot extend an RF key-up.
        #[cfg(k6_analog_cw_tx)]
        if self.id==3 && self.analog_active && app.analog_cw_tx_busy() {
            app.abort_analog_cw_tx(syst);
        }
        if self.dispatcher.callback != 0 {
            if unsafe {vm_dispatch(&mut self.dispatcher,0,core::ptr::null_mut())} != 0 {
                self.failed=true;
            }
            crate::rl!("K6 RESIDENT stopped id={}",self.id);
        }
        // Restore the requested unavailable logical modulation immediately.
        // Call even after guard corruption; never jump through damaged code.
        #[cfg(k6_analog_rx)]
        if self.analog_active {
            app.analog_rx_profile(syst,0);
        }
        #[cfg(not(k6_analog_rx))]
        let _ = (app,syst);
        self.analog_active=false;
        #[cfg(k6_analog_cw_tx)]
        {self.tx_capable=false;app.analog_cw_tx_permit(false);}
        self.id=0;
        self.slot=-1;
    }
    pub fn tick(&mut self, app:&mut crate::app::App, syst:&mut cortex_m::peripheral::SYST, refresh:bool) {
        self.check_guard();
        #[cfg(k6_analog_cw_tx)]
        let keyed_cw=self.id==3 && self.analog_active && app.analog_cw_tx_busy();
        #[cfg(not(k6_analog_cw_tx))]
        let keyed_cw=false;
        if self.failed || app.resident_arena_busy() ||
            app.mode()!=crate::app::Mode::Standby ||
            ((app.is_transmitting() || app.cw_key_down()) && !keyed_cw) ||
            app.power_save_is_asleep() {
            self.stop(app,syst); return;
        }
        let side=app.watching_index();
        let id=match app.side_modulation(side) {
            crate::device::radio::Modulation::Unavailable(id) if (32..=254).contains(&id)
                || (cfg!(k6_analog_rx) && (id==1 || id==2 || id==3)) => id,
            _ => {self.stop(app,syst);return;}
        };
        let freq=app.watching_freq_hz();
        // Even identical IDs on different VFOs have distinct state lifetimes.
        let mut changed=self.id!=id || self.side!=side;
        if changed {
            self.stop(app,syst);
            if self.failed {return;}
            self.id=id;
            self.side=side;
            self.slot=app.resident_mode_slot(id);
        } else if refresh {
            let slot=app.resident_mode_slot(id);
            if slot!=self.slot {
                changed=true;
                self.stop(app,syst);
                if self.failed {return;}
                self.id=id;
                self.side=side;
                self.slot=slot;
            }
        }
        if self.slot<0 {return;}
        if self.dispatcher.callback==0 {
            // Retry a malformed/transiently missing image only on discovery
            // refresh, except on the initial selection.
            if !refresh && !changed {return;}
            self.freq=freq;
            app.resident_invalidate_cached_module();
            unsafe {
                core::ptr::write_volatile(Self::guard(),GUARD);
                let mut info=ResidentInfo::default();
                let cap=crate::hal::arena::ARENA_BYTES-STACK_RESERVE-4;
                if app.resident_mode_load(id,self.slot,cap,&mut info)<=0 {return;}
                // Loader checks profile v2 and the authenticated image, but
                // the native host independently restricts hardware selection.
                if (id==1 || id==2 || id==3) && (!cfg!(k6_analog_rx) || info.rx_profile!=id) {return;}
                if id>=32 && info.rx_profile!=0 {return;}
                // Even after full image integrity verification, TX is a
                // separate, explicit keyed-CW capability; AM/USB never TX.
                #[cfg(k6_analog_cw_tx)]
                {
                    if info.tx_profile!=0 && !(id==3 && info.tx_profile==3) {return;}
                    self.tx_capable=id==3 && info.tx_profile==3;
                }
                let base=crate::hal::arena::base();
                let cb=base.add(16+info.callback as usize) as usize|1;
                let state=base.add(info.state_offset as usize).cast::<u32>();
                core::arch::asm!("dsb","isb",options(nostack,preserves_flags));
                if vm_dispatch(&mut self.dispatcher,cb,state)!=0 {self.failed=true;return;}
            }
            #[cfg(k6_analog_rx)]
            if id==1 || id==2 || id==3 {
                app.analog_rx_profile(syst,id);
                self.analog_active=true;
                #[cfg(k6_analog_cw_tx)]
                app.analog_cw_tx_permit(self.tx_capable);
            }
            crate::rl!("K6 RESIDENT started id={} slot={}",id,self.slot);
        } else if self.freq!=freq {
            if unsafe {vm_event(&mut self.dispatcher,3,0)}!=0 {self.failed=true;return;}
            // A host-owned retune may have restored the logical unavailable
            // hardware configuration. Reassert only the authenticated RX
            // profile for this still-active provider, never a TX mode.
            #[cfg(k6_analog_rx)]
            if self.analog_active {app.analog_rx_profile(syst,id);}
        }
        self.freq=freq;
        // No callbacks into the resident during keyed CW or TX hang time.
        if !keyed_cw && unsafe {vm_event(&mut self.dispatcher,2,freq)}!=0 {
            self.failed=true;
        }
    }
}
