#!/usr/bin/env python3
"""Experimental Scan API32: preserve the exact preceding optional ABI slots."""
from pathlib import Path
p=Path(__file__).resolve().parent/'build/aura-fd6818b-port/src/app/pager.rs'
s=p.read_text()
if 'pub scan_iq:' in s:
    raise SystemExit('Scan DSP patch already applied; rebuild from clean generated source')
# Initially qualify the API25 host only; do not silently collide with experimental tails.
import os
mailbox=os.environ.get('K6_NATIVE_INBOX')=='1'
for field in ('resource_open','fsk_async','mic_stream','fsk4800_rx'):
    if f'pub {field}:' in s:
        raise SystemExit('Scan DSP: optional ABI tails not yet qualified')
if mailbox:
    assert 'pub mode_info:' in s and 'pub mb_version:' in s
    anchor='        pub publish_rx: unsafe extern "C" fn(u16, *const u8, u16) -> i32,'
else:
    assert 'pub mode_info:' not in s and 'pub mb_version:' not in s
    anchor='        pub cancel_poll: unsafe extern "C" fn() -> i32,'
assert s.count(anchor)==1
s=s.replace(anchor,anchor+('' if mailbox else '''
        // ABI26-27 reserved when mailbox is absent.
        pub scan_mode_info_stub: usize,
        pub scan_mailbox_stubs: [usize;7],''')+'''
        pub scan_resource_open: unsafe extern "C" fn(u32)->i32,
        pub scan_resource_read: unsafe extern "C" fn(u32,u32,*mut u8,u32)->i32,
        pub scan_fsk_async: unsafe extern "C" fn(u32,*const u16,u32)->i32,
        pub scan_mic_stream: unsafe extern "C" fn(u32,*mut u8,u32)->i32,
        pub scan_fsk4800_rx: unsafe extern "C" fn(u32,*mut u16,u32)->i32,
        pub scan_iq: unsafe extern "C" fn(*mut u8,u32,u32)->i32,
        pub scan_surf: unsafe extern "C" fn(usize,u32)->i32,''')
anchor='    publish_rx: mod_mb_publish_rx,' if mailbox else '    cancel_poll: mod_cancel_poll,'
assert s.count(anchor)==1
s=s.replace(anchor,anchor+('' if mailbox else '''
    scan_mode_info_stub: 0,
    scan_mailbox_stubs: [0;7],''')+'''
    scan_resource_open: scan_resource_open_unavailable,
    scan_resource_read: scan_resource_read_unavailable,
    scan_fsk_async: scan_fsk_async_unavailable,
    scan_mic_stream: scan_mic_stream_unavailable,
    scan_fsk4800_rx: scan_fsk4800_rx_unavailable,
    #[cfg(not(k6_no_scan))]
    scan_iq: mod_scan_iq,
    #[cfg(k6_no_scan)]
    scan_iq: scan_iq_unavailable,
    #[cfg(not(k6_no_scan))]
    scan_surf: mod_scan_surf,
    #[cfg(k6_no_scan)]
    scan_surf: scan_surf_unavailable,''')
a='    level: if '
assert s.count(a)==1
start=s.index(a);end=s.index('\n',start)
s=s[:start]+'    level: if cfg!(k6_no_scan) { 27 } else { 33 },'+s[end:]
s+='''
unsafe extern "C" fn scan_resource_open_unavailable(_:u32)->i32{-1}
unsafe extern "C" fn scan_resource_read_unavailable(_:u32,_:u32,_:*mut u8,_:u32)->i32{-1}
unsafe extern "C" fn scan_fsk_async_unavailable(_:u32,_:*const u16,_:u32)->i32{-1}
unsafe extern "C" fn scan_mic_stream_unavailable(_:u32,_:*mut u8,_:u32)->i32{-1}
unsafe extern "C" fn scan_fsk4800_rx_unavailable(_:u32,_:*mut u16,_:u32)->i32{-1}
unsafe extern "C" fn mod_scan_iq(frame:*mut u8,bytes:u32,ratio:u32)->i32{
    // 2560 B acquisition + 4 B rate + 128 B levels. Reject pointers
    // outside live module scratch before any hardware operation.
    const SIZE:usize=2692;
    let p=frame as usize;
    let c=unsafe{&*addr_of!(MOD_CTX)};
    if c.app.is_null() || c.tx || c.tone_active || p%4!=0 || p<c.scratch
        || (bytes as usize)<SIZE || p.checked_add(SIZE).map_or(true,|end|end>scratch_end())
        || !matches!(ratio,4|8|16|32) || unsafe{mod_power_off_requested()} {return -3;}
    let (app,_)=unsafe{mod_ctx()};
    if app.radio_mut().ptt_asserted(){return -4;}
    unsafe extern "C" {fn k6_if_scan_frame(api:*const ffi::K6Api,frame:*mut u8,ratio:u32)->i32;}
    #[cfg(not(k6_scan_fft_page))]
    {unsafe{k6_if_scan_frame(&MOD_API,frame,ratio)}}
    #[cfg(k6_scan_fft_page)]
    {
        // Exact placement of page 21, not just any caller-supplied scratch.
        if c.stack_from_arena || arena::ARENA_BYTES != 11776
            || p.checked_add(SIZE) != Some(arena::end().saturating_sub(1040)) {return -10;}
        unsafe extern "C" {fn k6_if_scan_capture(api:*const ffi::K6Api,frame:*mut u8,ratio:u32)->i32;}
        let rc=unsafe{k6_if_scan_capture(&MOD_API,frame,ratio)};
        if rc!=0{return rc;}
        // The retired DMA ring is now private scratch, never the module image.
        // Use the disjoint callback stack, no LCD or live dispatch inside it.
        let mut call=ScanFftCall{frame,result:-10};
        unsafe{ffi::km_call_host_stack(scan_fft_on_stack,core::ptr::addr_of_mut!(call).cast(),module_lcd_stack_top())};
        call.result
    }
}
'''
s+='''
unsafe extern "C" fn mod_scan_surf(zoom_hook:usize,flags:u32)->i32{
    let c=unsafe{&*addr_of!(MOD_CTX)};
    if c.app.is_null() || c.tx || c.tone_active || unsafe{mod_power_off_requested()}
        || zoom_hook & 1 == 0 || zoom_hook < arena::base() as usize+16 || zoom_hook >= c.scratch
        || (flags>>8)>30 || (flags&255)>3 {return -3;}
    let (app,_)=unsafe{mod_ctx()};
    if app.radio_mut().ptt_asserted(){return -4;}
    unsafe extern "C" {fn k6_scan_surf_main(api:*const ffi::K6Api,zoom_hook:usize,flags:u32)->i32;}
    unsafe{k6_scan_surf_main(&MOD_API,zoom_hook,flags)}
}
'''
s+='''

#[cfg(k6_no_scan)]
unsafe extern "C" fn scan_iq_unavailable(_: *mut u8, _:u32, _:u32)->i32{-1}
#[cfg(k6_no_scan)]
unsafe extern "C" fn scan_surf_unavailable(_:usize, _:u32)->i32{-1}
'''
p.write_text(s)
