#!/usr/bin/env python3
"""Cooperative live SCREENSHOT/VIRTUAL_KEY dispatch while native modules execute.

The foreground UART dispatcher is paused during synchronous module execution.
Poll the same fixed V1 remote UI commands at module-owned checkpoints, without
touching RF/clock/flash or invoking the full main-loop App dispatcher.
"""
from pathlib import Path
root=Path(__file__).resolve().parent/'build/aura-fd6818b-port/src'
p=root/'cps/live.rs'
s=p.read_text()
anchor='        CAPS if req.arg == 0 => {'
assert s.count(anchor)==1
a=s.index(anchor); b=s.index('        #[cfg(k6_health_telemetry)]',a)
arm=s[a:b]
assert arm.rstrip().endswith('}')
body=arm[arm.index('            let flags:'):arm.rfind('        }')]
s=s[:a]+'''        CAPS if req.arg == 0 => reply_caps(req),
'''+s[b:]
s=s.replace('const _: () = assert!(core::mem::size_of::<st7565::GraphicsPageBuffer<128,8>>() == 1120);',
'''const _: () = assert!(core::mem::size_of::<st7565::GraphicsPageBuffer<128,8>>() == 1120);''')
# Extract exactly the standard CAPS flags; the same function is used during modules.
fn='''fn reply_caps(req:&Request) {
'''+body.replace('                | if cfg!(k6_remote_ui) {524288 | 1048576} else {0};','''                | if cfg!(k6_remote_ui) {524288 | 1048576} else {0}
                | if cfg!(k6_module_remote) {2097152} else {0};''')+'''}

'''
assert '2097152' in fn
pos=s.index('fn screen_capture(req:')
s=s[:pos]+fn+s[pos:]
s+='''
// Remote module UI: 14-byte V1 only, CRC checked by the existing decoder.
// No unbounded UART wait, no heap, no synthetic GPIO or module interruption.
// A virtual key lasts 250 ms (tap) or 1,200 ms (long); the radio owns expiry.
#[cfg(k6_module_remote)]
struct ModUi {tail:[u8;14], n:usize, key:u8, at:u16, duration:u16}
#[cfg(k6_module_remote)]
static mut MOD_UI:ModUi=ModUi{tail:[0;14],n:0,key:0,at:0,duration:0};
#[cfg(k6_module_remote)]
static mut PENDING_SCREEN:Option<Request>=None;
#[cfg(k6_module_remote)]
pub fn module_screen_service_pending(){
    // Run only on the host LCD stack after the physical display flush.
    let req=unsafe{(*core::ptr::addr_of_mut!(PENDING_SCREEN)).take()};
    if let Some(req)=req {screen_capture(&req,true);}
}

#[cfg(k6_module_remote)]
fn module_request(b:u8)->Option<Request>{
    let m=unsafe{&mut *core::ptr::addr_of_mut!(MOD_UI)};
    if m.n<14 {m.tail[m.n]=b;m.n+=1;}
    else {m.tail.copy_within(1..,0);m.tail[13]=b;}
    if m.n==14 {
        if let Some(req)=decode(&m.tail) {m.n=0;return Some(req);}
    }
    None
}
#[cfg(k6_module_remote)]
fn module_handle_ui(req:Request){
    let off=crate::board::power_switch_off(unsafe{&*kd32f328_pac::Gpioa::ptr()});
    match req.cmd{
        CAPS if req.arg==0 => reply_caps(&req),
        SCREENSHOT if req.arg==0 => {
            if off {reply(&req,&[BUSY]);}
            else {
                let queue=unsafe{&mut *core::ptr::addr_of_mut!(PENDING_SCREEN)};
                if queue.is_some(){reply(&req,&[BUSY]);}
                else {*queue=Some(req);}
            }
        }
        VIRTUAL_KEY if req.arg & !0x11f==0 => {
            // Never permit synthetic TX/PTT. The physical switch always wins.
            const MAP:[u8;21]=[
                b'0',b'1',b'2',b'3',b'4',b'5',b'6',b'7',b'8',b'9',
                b'*',b'#',b'M',b'X',b'U',b'D',b'V',b'W',b'N',b'A',b'B'];
            let i=(req.arg&255) as usize;
            let busy=off || crate::app::pager::module_remote_tx_busy();
            if busy {reply(&req,&[BUSY]);}
            else if i>=MAP.len(){reply(&req,&[INVALID]);}
            else{
                let m=unsafe{&mut *core::ptr::addr_of_mut!(MOD_UI)};
                m.key=MAP[i];m.at=crate::hal::uptime::now();
                m.duration=if req.arg&0x100!=0 {12_000} else {2_500};
                reply(&req,&[OK]);
            }
        }
        _ => reply(&req,&[INVALID]),
    }
}
#[cfg(k6_module_remote)]
pub fn module_key()->i32{
    let m=unsafe{&mut *core::ptr::addr_of_mut!(MOD_UI)};
    if m.key!=0 && crate::hal::uptime::now().wrapping_sub(m.at)>=m.duration {m.key=0;}
    m.key as i32
}
#[cfg(k6_module_remote)]
pub fn module_ui_clear(){
    let m=unsafe{&mut *core::ptr::addr_of_mut!(MOD_UI)};
    m.key=0;m.n=0;m.duration=0;
    unsafe{*core::ptr::addr_of_mut!(PENDING_SCREEN)=None;}
}
#[cfg(k6_module_remote)]
pub fn module_ui_poll(){
    if uart::binary_mode(){return;}
    // A foreground module can be launched without a RUN_COOP cancel token.
    // Always service UI, but preserve token-bound V2 cancellation when armed.
    for _ in 0..64 {
        let Some(b)=uart::take_byte() else {break;};
        #[cfg(feature="spilib")]
        {
            let c=unsafe{&mut *core::ptr::addr_of_mut!(CANCEL)};
            if c.armed && !c.accepted && c.byte(b){
                c.accepted=true;
                reply(&Request{cmd:RUN_CANCEL,seq:c.seq,arg:0},&[OK]);
            }
        }
        if let Some(req)=module_request(b){module_handle_ui(req);}
    }
}
'''
# cancel_poll consumes RX bytes in old behavior, make it delegate to shared parser
a=s.index('pub fn cancel_poll()->i32 {')
b=s.index('// RAM staging is a single',a)
s=s[:a]+'''pub fn cancel_poll()->i32 {
    if uart::binary_mode(){return -1;}
    #[cfg(k6_module_remote)]
    {
        module_ui_poll();
        let c=unsafe{&*core::ptr::addr_of!(CANCEL)};
        return if !c.armed {-1} else if c.accepted {1} else {0};
    }
    #[cfg(not(k6_module_remote))]
    {
        let state=unsafe{&mut *core::ptr::addr_of_mut!(CANCEL)};
        if !state.armed{return -1;}
        if state.accepted{return 1;}
        for _ in 0..64 {
            let Some(b)=uart::take_byte() else {break;};
            if state.byte(b) {
                state.accepted=true;
                reply(&Request{cmd:RUN_CANCEL,seq:state.seq,arg:0},&[OK]);
                return 1;
            }
        }
        0
    }
}

'''+s[b:]

# The ordinary framebuffer is stale during native module draw_pages(): modules
# draw 128-byte pages directly to LCD SPI. Render their actual MOD_SCREEN
# with the SAME renderer as the physical LCD, on demand, no second framebuffer.
assert s.count('fn screen_capture(req: &Request) {') == 1
s=s.replace('fn screen_capture(req: &Request) {','fn screen_capture(req: &Request,in_module:bool) {',1)
old='''    for page in 0..8usize {
        for half in 0..2usize {
            let chunk=page*2+half;
            let pixels=unsafe {core::slice::from_raw_parts(base.add(page*140+12+half*64),64)};'''
new='''    for page in 0..8usize {
        #[cfg(k6_module_remote)]
        let mut module_page=[0u8;128];
        #[cfg(k6_module_remote)]
        if in_module {crate::ui::module_screen_page(page as u8,&mut module_page);}
        #[cfg(not(k6_module_remote))]
        let _=in_module;
        for half in 0..2usize {
            let chunk=page*2+half;
            #[cfg(k6_module_remote)]
            let pixels:&[u8]=if in_module {
                &module_page[half*64..half*64+64]
            } else {unsafe {core::slice::from_raw_parts(base.add(page*140+12+half*64),64)}};
            #[cfg(not(k6_module_remote))]
            let pixels=unsafe {core::slice::from_raw_parts(base.add(page*140+12+half*64),64)};'''
assert s.count(old)==1
s=s.replace(old,new,1)
assert s.count('else {screen_capture(req);}')==1
s=s.replace('else {screen_capture(req);}','else {screen_capture(req,false);}',1)

p.write_text(s)
# Module renderer is the precise source of LCD pixels when draw_pages() is used.
p=root/'ui/mod.rs'
ui=p.read_text()
ui+='''
#[cfg(k6_module_remote)]
pub(crate) fn module_screen_page(page:u8,buf:&mut [u8;128]){
    let m=unsafe{&*core::ptr::addr_of!(crate::app::pager::MOD_SCREEN)};
    pager::draw_mod_page(buf,page,m);
}
'''
p.write_text(ui)
p=root/'app/pager.rs'
s=p.read_text()
# append API34 to Scan API33
anchor='        pub scan_surf: unsafe extern "C" fn(usize,u32)->i32,'
assert s.count(anchor)==1
s=s.replace(anchor,anchor+'\n        pub scan_key: unsafe extern "C" fn()->i32,')
anchor='    scan_surf: mod_scan_surf,'
assert s.count(anchor)==1
s=s.replace(anchor,anchor+'\n    #[cfg(not(k6_no_scan))]\n    scan_key: mod_scan_key,\n    #[cfg(k6_no_scan)]\n    scan_key: scan_key_unavailable,')
anchor='    level: if cfg!(k6_no_scan) { 27 } else { 33 },'
assert s.count(anchor)==1
s=s.replace(anchor,'    level: if cfg!(k6_no_scan) { 28 } else { 34 },')
# Called by both modules' GPIO keypad scanner after physical keys are checked.
s+='''

#[cfg(k6_module_remote)]
pub fn module_remote_tx_busy()->bool {
    let c=unsafe{&*addr_of!(MOD_CTX)};
    c.app.is_null() || c.tx || unsafe{mod_power_off_requested()}
}

unsafe extern "C" fn mod_scan_key()->i32{
    #[cfg(k6_module_remote)]
    {
        crate::cps::live::module_ui_poll();
        return crate::cps::live::module_key();
    }
    #[cfg(not(k6_module_remote))]
    {-1}
}
'''
# Queue screenshot on module stack; render on firmware's existing host LCD
# stack after a module flush to avoid overflowing native call frames.
anchor='    unsafe { *addr_of_mut!(MOD_LCD_RESULT) = result };\n}'
assert s.count(anchor)==1
s=s.replace(anchor,'''    #[cfg(k6_module_remote)]
    crate::cps::live::module_screen_service_pending();
    unsafe { *addr_of_mut!(MOD_LCD_RESULT) = result };
}''',1)
# Poll at API checkpoints, away from DMA acquisition and LCD drawing.
anchor='unsafe extern "C" fn mod_ms() -> u32 {\n    mod_tx_guard();'
assert s.count(anchor)==1
s=s.replace(anchor,'''unsafe extern "C" fn mod_ms() -> u32 {
    #[cfg(k6_module_remote)]
    crate::cps::live::module_ui_poll();
    mod_tx_guard();''')
anchor='unsafe extern "C" fn mod_lcd_flush() -> i32 {\n    mod_tx_guard();'
assert s.count(anchor)==1
s=s.replace(anchor,'''unsafe extern "C" fn mod_lcd_flush() -> i32 {
    #[cfg(k6_module_remote)]
    crate::cps::live::module_ui_poll();
    mod_tx_guard();''')
# Make standard API key_down consistent with virtual key for legacy modules.
anchor='''    pressed.is_some() as i32
}'''
assert s.count(anchor)==1
s=s.replace(anchor,'''    #[cfg(k6_module_remote)]
    if crate::cps::live::module_key()!=0 {return 1;}
    pressed.is_some() as i32
}''',1)
# Clear queued input and pending screen on BOTH sides of native execution.
# This must be in run_module, not just the library return-to-Aura path:
# RAM runs and OTA invocations use the same runner.
anchor='fn run_module(app: &mut App, syst: &mut SYST) {'
assert s.count(anchor)==1
s=s.replace(anchor,anchor+'\n    #[cfg(k6_module_remote)]\n    crate::cps::live::module_ui_clear();',1)
anchor='    rl!("K6 MOD ret={} ({:#x}) in {} ms stack_free={} B", ret, ret, ms, sfree);'
assert s.count(anchor)==1
s=s.replace(anchor,'    #[cfg(k6_module_remote)]\n    crate::cps::live::module_ui_clear();\n'+anchor,1)
s += '''
#[cfg(k6_no_scan)]
unsafe extern "C" fn scan_key_unavailable()->i32{-1}

const _: () = {
    assert!(core::mem::offset_of!(ffi::K6Api, cancel_poll) == 252);
    assert!(core::mem::offset_of!(ffi::K6Api, scan_resource_open) == 288);
    assert!(core::mem::offset_of!(ffi::K6Api, scan_iq) == 308);
    assert!(core::mem::offset_of!(ffi::K6Api, scan_surf) == 312);
    assert!(core::mem::offset_of!(ffi::K6Api, scan_key) == 316);
    assert!(core::mem::size_of::<ffi::K6Api>() == 320);
};
#[cfg(k6_native_inbox)]
const _: () = {
    assert!(core::mem::offset_of!(ffi::K6Api, mode_info) == 256);
    assert!(core::mem::offset_of!(ffi::K6Api, mb_version) == 260);
    assert!(core::mem::offset_of!(ffi::K6Api, publish_rx) == 284);
    assert!(core::mem::size_of::<K6MbBus>() == 708);
    assert!(core::mem::offset_of!(K6MbBus, tx) == 8);
    assert!(core::mem::offset_of!(K6MbBus, rx) == 164);
};
'''
p.write_text(s)
