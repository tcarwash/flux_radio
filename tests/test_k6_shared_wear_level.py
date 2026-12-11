"""Run the actual generated shared storage primitives against a NOR model."""
from pathlib import Path
import subprocess
import pytest
ROOT=Path(__file__).resolve().parents[1]
@pytest.mark.parametrize("length",[8,64,212])
def test_shared_records(tmp_path,length):
    source=ROOT/'firmware/k6-aura/apply-shared-wear-level.py'
    # Include the exact overlay output with a test CRC and NOR driver.
    path=tmp_path/'src/hal/wear_leveled.rs'
    path.parent.mkdir(parents=True)
    path.write_text('use crate::drivers::norflash::{NorFlash, SECTOR_SIZE};\nfn crc16_xmodem(data:&[u8])->u16{let mut c=0u16;for &b in data{c^=(b as u16)<<8;for _ in 0..8{c=if c&0x8000!=0{(c<<1)^0x1021}else{c<<1};}}c}\nconst CLEAR_MASK: [u8;8]=[0;8];\npub struct WearLeveledRegion<const N:usize>;')
    subprocess.run(['python3',str(source),str(tmp_path)],check=True)
    main=tmp_path/'main.rs'
    main.write_text('''
mod drivers {pub mod norflash {
pub const SECTOR_SIZE:u32=4096;
pub struct NorFlash{pub mem:[u8;8192],pub writes:u32,pub erases:u32}
impl NorFlash{
pub fn read_bytes(&mut self,a:u32,b:&mut [u8]){b.copy_from_slice(&self.mem[a as usize..a as usize+b.len()]);}
pub fn write_bytes(&mut self,a:u32,b:&[u8]){self.writes+=1;for (x,y) in self.mem[a as usize..a as usize+b.len()].iter_mut().zip(b){*x&=*y;}}
pub fn erase_sector(&mut self,a:u32){self.erases+=1;self.mem[a as usize..a as usize+4096].fill(255);}
}}}
#[path="src/hal/wear_leveled.rs"] mod wear;
fn main(){
use drivers::norflash::NorFlash;
let mut f=NorFlash{mem:[255;8192],writes:0,erases:0};
let r=wear::WearLeveledRegion::<LENGTH>::new(0,16);
assert!(r.load(&mut f).is_none());
let max=(4080/(LENGTH+2)).min(128);
for i in 0..max+3{
 let b=[i as u8;LENGTH];r.save(&mut f,&b);assert_eq!(r.load(&mut f),Some(b));
 let w=f.writes;r.save(&mut f,&b);assert_eq!(w,f.writes);
}
assert!(f.erases>=1);
assert!(f.mem[4096..].iter().all(|&b|b==255));
let index=(max+2)%max; // current index after wrap, initial save uses slot 1
let _=index;
let free=(0..max).find(|i| f.mem[i/8]&(1<<(i%8))!=0).unwrap();
f.mem[16+free*(LENGTH+2)]^=1;
assert!(r.load(&mut f).is_none());
}
'''.replace('LENGTH',str(length)))
    out=tmp_path/'check'
    subprocess.run(['rustc','--edition=2021','-O',str(main),'-o',str(out)],check=True)
    subprocess.run([str(out)],check=True)
