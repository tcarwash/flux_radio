#!/usr/bin/env python3
"""Link-test-only shared loader and retired-ring FFT call; no physical install."""
from pathlib import Path
here=Path(__file__).resolve().parent
root=here/'build/aura-fd6818b-port/src/app'
p=root/'mod.rs';s=p.read_text();marker='#[cfg(any(k6_scan_fft_page,k6_channel_page,k6_theme_page,k6_foreground_pages))]\nmod system_page_runtime;\n'
if marker in s:raise SystemExit('system page runtime requires clean generated source')
p.write_text(s+'\n'+marker)
import os,sys
sys.path.insert(0,str(here.parents[1]/'tools'))
from k6_system_page_layout import rust_registry
runtime=(here/'system-page-runtime.rs').read_text()
runtime+='\nfn placement(id:u32)->Option<(usize,usize,u32)>{match id{\n'+rust_registry(os.environ.get("K6_SURF_DRAW_PAGE")=="1")+'    _=>None,\n}}\n'
runtime+='\n// These are the only registered leases for the research profile. Callers\n// still prove ownership (foreground or retired DMA), not merely an address.\n#[inline(never)]\npub(crate) unsafe fn registered(app:&mut super::App,id:u32,lease:u8)->Option<*mut u8>{\n    let (off,cap,functions)=placement(id)?;\n    if crate::hal::arena::ARENA_BYTES!=11776 || lease != match id{21=>1,22=>2,_=>0}{return None;}\n    let dst=unsafe{crate::hal::arena::base().add(off)};\n    let bytes=unsafe{core::slice::from_raw_parts_mut(dst,cap)};\n    if load(app,bytes,id,functions)<0{return None;}\n    Some(dst)\n}\n'
(root/'system_page_runtime.rs').write_text(runtime)
p=root/'pager.rs';s=p.read_text()
assert 'struct ScanFftCall' not in s and 'scan_fft_on_stack' in s
s+='''
#[cfg(k6_scan_fft_page)]
struct ScanFftCall {frame:*mut u8,result:i32}
#[cfg(k6_scan_fft_page)]
unsafe extern "C" fn scan_fft_on_stack(raw:*mut core::ffi::c_void){
    let call=unsafe{&mut *raw.cast::<ScanFftCall>()};
    let (app,_)=unsafe{mod_ctx()};
    if unsafe{mod_power_off_requested()} || app.radio_mut().ptt_asserted(){call.result=-4;return;}
    // DMA has stopped and clocks/routing are restored before this call.
    // No other scratch owner or callback is allowed while the page is live.
    let Some(dst)=(unsafe{super::system_page_runtime::registered(app,21,1)}) else{return;};
    if dst!=call.frame{return;}
    if unsafe{mod_power_off_requested()} || app.radio_mut().ptt_asserted(){call.result=-4;return;}
    let entry=unsafe{core::ptr::read_unaligned(call.frame.add(24).cast::<u32>())};
    let f:unsafe extern "C" fn(*mut u8,*mut u8)=unsafe{core::mem::transmute(entry)};
    unsafe{f(call.frame.add(2048),call.frame.add(2564))};
    call.result=0;
}
'''
p.write_text(s)

if os.environ.get('K6_FOREGROUND_PAGES')=='1':
    p=root/'chanmgr.rs';s=p.read_text()
    start=s.index('pub(super) fn load_system_page(');end=s.index('\n#[cfg(k6_channel_page)]',start)
    s=s[:start]+'''pub(super) fn load_system_page(app:&mut App,id:u32,functions:u32)->Option<*mut u8>{
    if !matches!((id,functions),(18,2)|(20,1)) || !super::pager::foreground_page_allowed(app){return None;}
    // 2 KiB registered lease, UI stack grows down from arena end.
    let sp=cortex_m::register::msp::read() as usize;
    let base=crate::hal::arena::base() as usize;
    if sp<base+2048+1024 || sp>crate::hal::arena::end(){return None;}
    unsafe{super::system_page_runtime::registered(app,id,0)}
}
'''+s[end:];p.write_text(s)
    p=root/'pager.rs';s=p.read_text();s+='''
#[cfg(k6_foreground_pages)]
pub(super) fn foreground_page_allowed(app:&mut App)->bool{
    !app.is_transmitting() && !app.pager.play_pending && !stream_on()
    && !app.radio_mut().ptt_asserted() && !unsafe{mod_power_off_requested()}
    && unsafe{(*addr_of!(MOD_CTX)).app.is_null() && core::ptr::read_volatile(addr_of!(LIVE_JOB)).is_none() && core::ptr::read_volatile(addr_of!(LIVE_ACTIVE)).is_none()
        && PENDING_LIB_SLOT==255 && !PENDING_MENU_OPEN}
}
''';p.write_text(s)

if os.environ.get('K6_SURF_DRAW_PAGE')=='1':
    p=root/'pager.rs';s=p.read_text();s+='''
// Wide SURF owns the state prefix. IQ is synchronous and has returned before
// each draw; load again because its workspace can overwrite this page.
#[cfg(k6_surf_draw_page)]
struct SurfDrawLoad {dst:*mut u8}
#[cfg(k6_surf_draw_page)]
unsafe extern "C" fn surf_draw_load(raw:*mut core::ffi::c_void){
    let call=unsafe{&mut *raw.cast::<SurfDrawLoad>()};
    let (app,_)=unsafe{mod_ctx()};
    if unsafe{mod_power_off_requested()} || app.radio_mut().ptt_asserted(){return;}
    if let Some(dst)=unsafe{super::system_page_runtime::registered(app,22,2)}{call.dst=dst;}
}
#[cfg(k6_surf_draw_page)]
#[no_mangle]
unsafe extern "C" fn k6_scan_draw_overlay(state:*mut u8,glyphs:*const u16)->i32{
    let c=unsafe{&*addr_of!(MOD_CTX)};
    let dst=unsafe{arena::base().add(7664)};
    if c.app.is_null() || c.tx || c.tone_active || c.stack_from_arena
        || state as usize!=c.scratch || c.scratch.checked_add(2880).map_or(true,|end|end>dst as usize)
        || scratch_end()!=dst as usize+3072 {return -10;}
    let mut call=SurfDrawLoad{dst:core::ptr::null_mut()};
    unsafe{ffi::km_call_host_stack(surf_draw_load,core::ptr::addr_of_mut!(call).cast(),module_lcd_stack_top())};
    if call.dst!=dst{return -10;}
    if unsafe{mod_power_off_requested()}{return -4;}
    let entry=unsafe{core::ptr::read_unaligned(dst.add(24).cast::<u32>())};
    let f:unsafe extern "C" fn(*mut u8,*const u16)->i32=unsafe{core::mem::transmute(entry)};
    // Render on the ordinary module stack; lcd_flush owns its own callback stack.
    unsafe{f(state,glyphs)}
}
''';p.write_text(s)
