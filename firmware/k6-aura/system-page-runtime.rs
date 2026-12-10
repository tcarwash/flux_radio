// Shared read-only KSD1 loader; caller owns the destination and a separate stack.
// Does not reset the module engine, write flash, or execute anything itself.
#[inline(never)]
pub(crate) fn load(app:&mut super::App,dst:&mut [u8],id:u32,functions:u32)->i32 {
    load_with(&mut |a,b|app.storage_mut().norflash.read_bytes_checked(a,b),dst,id,functions)
}
// Also usable before App foreground drawing and during the exclusive cable session.
#[inline(never)]
pub(crate) fn load_with(read:&mut dyn FnMut(u32,&mut [u8])->bool,dst:&mut [u8],id:u32,functions:u32)->i32 {
    if !(1..=255).contains(&id) || dst.len()>8192 || (dst.as_ptr() as usize)&3!=0 {return -10;}
    unsafe extern "C" {
        fn ks_entry_research(h:*const u8,e:*const u8,build:*const u8,cap:u32)->i32;
        fn ks_validate(slot:u32,dst:*mut u8,total:u32,id:u32,functions:u32,build:*const u8)->i32;
        static k6_build_id:[u8;8];
    }
    let build=core::ptr::addr_of!(k6_build_id).cast();
    let mut hdr=[0u8;12];let mut entry=[0u8;8];
    if !read(0x19c000,&mut hdr) || !read(0x19c010+id*8,&mut entry){return -10;}
    let n=unsafe{ks_entry_research(hdr.as_ptr(),entry.as_ptr(),build,dst.len() as u32)};
    if n<0{return n;}
    let address=u32::from_le_bytes([entry[0],entry[1],entry[2],entry[3]]);
    if !read(address,&mut dst[..n as usize]){return -10;}
    unsafe{ks_validate(0,dst.as_mut_ptr(),n as u32,id,functions,build)}
}
