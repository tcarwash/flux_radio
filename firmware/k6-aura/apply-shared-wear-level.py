"""Share flash record primitives across settings, VFO and channel-state sizes."""
from pathlib import Path
import sys
p=Path(sys.argv[1])/'src/hal/wear_leveled.rs';s=p.read_text()
a=s.index('const CLEAR_MASK:');assert s.count('pub struct WearLeveledRegion')==1
s=s[:a]+'''const CLEAR_MASK: [u8;8]=[0xfe,0xfc,0xf8,0xf0,0xe0,0xc0,0x80,0];

pub struct WearLeveledRegion<const N:usize>{base_addr:u32,header_size:u32}
impl<const N:usize> WearLeveledRegion<N>{
    pub const fn new(base_addr:u32,header_size:u32)->Self{Self{base_addr,header_size}}
    pub fn load(&self,flash:&mut NorFlash)->Option<[u8;N]>{
        let mut out=[0;N];
        if load_into(flash,self.base_addr,self.header_size,&mut out){Some(out)}else{None}
    }
    pub fn save(&self,flash:&mut NorFlash,payload:&[u8;N]){
        let mut scratch=[0;N];
        save_from(flash,self.base_addr,self.header_size,payload,&mut scratch);
    }
}
#[inline(never)]
fn free_slot(flash:&mut NorFlash,base:u32,max:u32)->u32{
    let mut bits=[0u8;32];
    let n=(max as usize).div_ceil(8);
    flash.read_bytes(base,&mut bits[..n]);
    for (i,&b) in bits[..n].iter().enumerate(){
        if b!=0{return i as u32*8+b.trailing_zeros();}
    }
    u32::MAX
}
#[inline(never)]
fn read_slot(flash:&mut NorFlash,addr:u32,out:&mut [u8])->bool{
    let mut crc=[0;2];
    flash.read_bytes(addr,out);
    flash.read_bytes(addr+out.len() as u32,&mut crc);
    u16::from_le_bytes(crc)==crc16_xmodem(out)
}
#[inline(never)]
fn write_slot(flash:&mut NorFlash,addr:u32,data:&[u8]){
    flash.write_bytes(addr,data);
    flash.write_bytes(addr+data.len() as u32,&crc16_xmodem(data).to_le_bytes());
}
#[inline(never)]
fn load_into(flash:&mut NorFlash,base:u32,header:u32,out:&mut [u8])->bool{
    let stride=out.len() as u32+2;
    let max=((SECTOR_SIZE-header)/stride).min(header*8);
    let i=free_slot(flash,base,max);
    i<max && read_slot(flash,base+header+i*stride,out)
}
#[inline(never)]
fn save_from(flash:&mut NorFlash,base:u32,header:u32,data:&[u8],scratch:&mut [u8]){
    let stride=data.len() as u32+2;
    let max=((SECTOR_SIZE-header)/stride).min(header*8);
    let i=free_slot(flash,base,max);
    if i<max && read_slot(flash,base+header+i*stride,scratch) && scratch==data{return;}
    if i<max-1{
        write_slot(flash,base+header+(i+1)*stride,data);
        flash.write_bytes(base+i/8,&[CLEAR_MASK[(i%8) as usize]]);
    }else{
        flash.erase_sector(base);
        write_slot(flash,base+header,data);
    }
}
'''
p.write_text(s)
