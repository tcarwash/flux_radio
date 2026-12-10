//! Offline Designer parser probe; not a registered system page or firmware ABI.
#![cfg_attr(target_arch="arm", no_std)]
#[path="theme-reader.rs"] mod theme_reader;
use core::ffi::c_void;

// Trap on unexpected panic in the offline Cortex-M0 harness. A production
// component must use the host recovery contract; do not install this page.
#[cfg(target_arch="arm")]
#[panic_handler]
fn panic(_: &core::panic::PanicInfo)->! {
    unsafe{core::arch::asm!("udf #0",options(noreturn))}
}

// Explicit 48-byte metadata wire record (not Rust struct layout or pointers).
// Output is untouched on rejection. Reader owns its storage and bounds.
#[no_mangle]
pub unsafe extern "C" fn theme_page_open(
    read:unsafe extern "C" fn(*mut c_void,u16,*mut u8,usize)->bool,
    ctx:*mut c_void,out:*mut [u8;48],
)->i32 {
    if out.is_null(){return -1;}
    let Some(t)=theme_reader::open(&mut |off,dst|unsafe{read(ctx,off,dst.as_mut_ptr(),dst.len())}) else{return -1;};
    let mut w=[0u8;48];
    w[..7].copy_from_slice(&[t.flags,t.font,t.inset,t.meter,t.splash,t.name_len,t.separate_names as u8]);
    w[8..16].copy_from_slice(&t.marker);
    for (i,v) in [t.logo_offset,t.name_offset,t.meter_offset,t.battery_offset,t.flat_offset,t.font_offset].iter().enumerate(){
        w[16+2*i..18+2*i].copy_from_slice(&v.to_le_bytes());
    }
    for (i,l) in t.layers.iter().enumerate(){
        let j=28+6*i;w[j]=l.kind;w[j+2..j+4].copy_from_slice(&l.offset.to_le_bytes());w[j+4..j+6].copy_from_slice(&l.len.to_le_bytes());
    }
    unsafe{out.write(w)};0
}
