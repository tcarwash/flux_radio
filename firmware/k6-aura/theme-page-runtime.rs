// Link-only migration: the caller owns an exclusive arena/flash lease.
use crate::{drivers::norflash::NorFlash,hal::arena,ui::theme_reader::{Theme,Layer}};
use core::ffi::c_void;
const CAP:usize=4096;
struct Call {nor:*mut NorFlash<'static>,addr:u32,len:u32,result:Option<Theme>}
fn word(b:&[u8],i:usize)->u16{u16::from_le_bytes([b[i],b[i+1]])}
fn decode(w:&[u8;48])->Theme{
    let mut marker=[0;8];marker.copy_from_slice(&w[8..16]);
    let mut layers=[Layer{kind:0,offset:0,len:0};3];
    for (i,l) in layers.iter_mut().enumerate(){let j=28+6*i;*l=Layer{kind:w[j],offset:word(w,j+2),len:word(w,j+4)};}
    Theme{flags:w[0],font:w[1],inset:w[2],meter:w[3],splash:w[4],name_len:w[5],separate_names:w[6]!=0,marker,logo_offset:word(w,16),name_offset:word(w,18),meter_offset:word(w,20),battery_offset:word(w,22),flat_offset:word(w,24),font_offset:word(w,26),layers}
}
unsafe extern "C" fn read(raw:*mut c_void,off:u16,dst:*mut u8,n:usize)->bool{
    let c=unsafe{&mut *raw.cast::<Call>()};let off=u32::from(off);
    if n>48 || off>c.len || n as u32>c.len-off{return false;}
    #[cfg(k6_live_system_research)]
    if c.addr==arena::base() as u32+CAP as u32 {
        unsafe{core::ptr::copy_nonoverlapping((c.addr+off) as *const u8,dst,n)};return true;
    }
    unsafe{(&mut *c.nor).read_bytes_checked(c.addr+off,core::slice::from_raw_parts_mut(dst,n))}
}
unsafe extern "C" fn execute(raw:*mut c_void){
    let c=unsafe{&mut *raw.cast::<Call>()};
    let dst=unsafe{core::slice::from_raw_parts_mut(arena::base(),CAP)};
    if super::system_page_runtime::load_with(&mut |a,b|unsafe{(&mut *c.nor).read_bytes_checked(a,b)},dst,23,1)<0{return;}
    let entry=unsafe{core::ptr::read_unaligned(dst.as_ptr().add(24).cast::<u32>())};
    let f:unsafe extern "C" fn(unsafe extern "C" fn(*mut c_void,u16,*mut u8,usize)->bool,*mut c_void,*mut [u8;48])->i32=unsafe{core::mem::transmute(entry)};
    let mut w=[0u8;48];
    // No live dispatch during parser callback; entry verified for exact build/address.
    cortex_m::asm::dsb();cortex_m::asm::isb();
    if unsafe{f(read,raw,&mut w)}==0{unsafe{(*raw.cast::<Call>()).result=Some(decode(&w))};}
}
// Main/cable stack may be very shallow. Borrow upper arena only after caller
// releases all other ownership. For an existing foreground arena stack, retain
// it and demand 4 KiB of measured separation from the 4 KiB page.
#[inline(never)]
pub(crate) unsafe fn open(nor:&mut NorFlash<'static>,addr:u32,len:u32)->Option<Theme>{
    #[cfg(k6_live_system_research)]
    let staged=addr==arena::base() as u32+CAP as u32 && len<=1024;
    #[cfg(not(k6_live_system_research))]
    let staged=false;
    if !(12..=8192).contains(&len) || (!staged && addr.checked_add(len)? > 0x200000) || arena::ARENA_BYTES!=11776{return None;}
    let mut call=Call{nor,addr,len,result:None};
    let sp=cortex_m::register::msp::read() as usize;let base=arena::base() as usize;
    unsafe extern "C" {static _stack_start:u32;static _stack_end:u32;fn km_call_on_stack(top:*mut u8,f:unsafe extern "C" fn(*mut c_void),arg:*mut c_void);}
    let raw=core::ptr::addr_of_mut!(call).cast();
    // Small live data is above the parser, below the audited stack guard.
    if sp>=base+CAP+4096+if staged{1024}else{0} && sp<=arena::end(){unsafe{execute(raw)};}
    else if staged{return None;}
    else if sp>=core::ptr::addr_of!(_stack_end) as usize+256 && sp<=core::ptr::addr_of!(_stack_start) as usize{
        unsafe{km_call_on_stack(arena::end() as *mut u8,execute,raw)};
    }else{return None;}
    call.result
}
// Existing ingress has verified tag and replay watermark. Copy and verify the
// exact bytes before lending the upload arena, then restore/recheck before KUL2.
#[inline(never)]
pub(crate) unsafe fn stage_validate(nor:&mut NorFlash<'static>,bytes:usize,slot:u8)->bool{
    if !(12..=8192).contains(&bytes){return false;}
    let sp=cortex_m::register::msp::read() as usize;
    unsafe extern "C" {static _stack_start:u32;static _stack_end:u32;}
    if sp<core::ptr::addr_of!(_stack_end) as usize+768 || sp>core::ptr::addr_of!(_stack_start) as usize{return false;}
    unsafe{super::theme_stage_copy::stage_copy(nor,arena::base(),bytes,slot,|nor,addr,len|open(nor,addr,len).is_some())}
}
