#!/usr/bin/env python3
"""Link-test-only shared loader and retired-ring FFT call; no physical install."""
from pathlib import Path
here=Path(__file__).resolve().parent
root=here/'build/aura-fd6818b-port/src/app'
p=root/'mod.rs';s=p.read_text();marker='#[cfg(k6_scan_fft_page)]\nmod system_page_runtime;\n'
if marker in s:raise SystemExit('FFT page requires clean generated source')
p.write_text(s+'\n'+marker)
(root/'system_page_runtime.rs').write_text((here/'system-page-runtime.rs').read_text())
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
    let ring=unsafe{core::slice::from_raw_parts_mut(call.frame,2048)};
    let r=super::system_page_runtime::load(app,ring,21,1);
    if r<0{call.result=r;return;}
    if unsafe{mod_power_off_requested()} || app.radio_mut().ptt_asserted(){call.result=-4;return;}
    let entry=unsafe{core::ptr::read_unaligned(call.frame.add(24).cast::<u32>())};
    let f:unsafe extern "C" fn(*mut u8,*mut u8)=unsafe{core::mem::transmute(entry)};
    unsafe{f(call.frame.add(2048),call.frame.add(2564))};
    call.result=0;
}
'''
p.write_text(s)
