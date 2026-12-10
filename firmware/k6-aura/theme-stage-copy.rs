// No publication or execution here. The verified cable caller owns the arena
// and SPI until the whole operation returns. The parser may overwrite arena.
use crate::drivers::norflash::NorFlash;
const STAGE:u32=0x1fc000;
fn word(b:&[u8],i:usize)->u16{u16::from_le_bytes([b[i],b[i+1]])}
#[inline(never)]
pub(crate) unsafe fn stage_copy(nor:&mut NorFlash<'static>,base:*mut u8,bytes:usize,slot:u8,validate:impl FnOnce(&mut NorFlash<'static>,u32,u32)->bool)->bool{
    if !(12..=8192).contains(&bytes) || !(slot<=8 || (16..32).contains(&slot)) || base.is_null(){return false;}
    unsafe extern "C" {fn km_tag_check(a:*const u8,code:u32)->i32;}
    let total=bytes+24;let mut header=[0u8;16];let mut tag=[0u8;8];let mut back=[0u8;64];
    {
        let data=unsafe{core::slice::from_raw_parts(base,total)};
        if data[..4]!=*b"K6M\x01" || data[12]!=1 || data[13]!=0x15 || data[15]!=slot || data[6]!=0 || data[7]!=0 || data[14]!=0 || bytes!=usize::from(word(data,4)) || bytes!=12+usize::from(word(data,20)){return false;}
        if unsafe{km_tag_check(data.as_ptr(),bytes as u32)}!=0{return false;}
        header.copy_from_slice(&data[..16]);tag.copy_from_slice(&data[total-8..]);
        for off in (0..total).step_by(4096){nor.erase_sector(STAGE+off as u32);}
        nor.write_bytes(STAGE,data);
        for (i,p) in data.chunks(64).enumerate(){if !nor.read_bytes_checked(STAGE+i as u32*64,&mut back[..p.len()])||back[..p.len()]!=*p{return false;}}
    }
    if !validate(nor,STAGE+16,bytes as u32){return false;}
    let restored=unsafe{core::slice::from_raw_parts_mut(base,total)};
    if !nor.read_bytes_checked(STAGE,restored) || restored[..16]!=header || restored[total-8..]!=tag{return false;}
    (unsafe{km_tag_check(restored.as_ptr(),bytes as u32)})==0
}
