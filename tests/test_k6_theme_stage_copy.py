"""Exercise the actual Rust copy/restore helper with real C tag checks and NOR faults."""
import subprocess,sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from k6_theme_package import pack
from modem import k6mod
K=ROOT/'c/k6';SRC=ROOT/'firmware/k6-aura/theme-stage-copy.rs'

@pytest.mark.parametrize('key',[None,bytes(range(16))])
def test_stage_copy_faults_and_tag_parity(tmp_path,key):
    source=tmp_path/'main.rs';blob=pack('flux');large=bytearray(b'K6T\x09'+(8188).to_bytes(2,'little')+bytes(8186));large[4:6]=(8192-12).to_bytes(2,'little')
    images=[k6mod.image(p,0,42,key,lib=24,theme=True) for p in (blob,bytes(large))]
    for i,img in enumerate(images):(tmp_path/f'image{i}').write_bytes(img)
    source.write_text('''
#[path="'''+str(SRC)+'''"] mod theme_stage_copy;
mod drivers {pub mod norflash {
 use std::marker::PhantomData;
 pub struct NorFlash<'a>{pub mem:Vec<u8>,pub reads:usize,pub erases:usize,pub writes:usize,pub fail:usize,pub partial:bool,pub _p:PhantomData<&'a ()>}
 impl NorFlash<'static>{pub fn new()->Self{Self{mem:vec![0;16384],reads:0,erases:0,writes:0,fail:0,partial:false,_p:PhantomData}}}
 impl NorFlash<'_>{
 pub fn read_bytes_checked(&mut self,a:u32,b:&mut[u8])->bool{assert!(a>=0x1fc000 && a+b.len() as u32<=0x200000);self.reads+=1;let off=(a-0x1fc000) as usize;if self.reads==self.fail{return false;}b.copy_from_slice(&self.mem[off..off+b.len()]);true}
 pub fn erase_sector(&mut self,a:u32){assert!(a>=0x1fc000 && a<0x200000 && a%4096==0);self.erases+=1;let off=(a-0x1fc000)as usize;self.mem[off..off+4096].fill(255);}
 pub fn write_bytes(&mut self,a:u32,b:&[u8]){assert_eq!(a,0x1fc000);self.writes+=1;let n=if self.partial{b.len()/2}else{b.len()};for i in 0..n{self.mem[i]&=b[i];}}
 }}}
use drivers::norflash::NorFlash;
fn main(){for name in std::env::args().skip(1){let img=std::fs::read(name).unwrap();let n=img.len()-24;
 for case in 0..10 {let mut nor=NorFlash::new();let mut a=vec![0x5au8;11776+32];let base=unsafe{a.as_mut_ptr().add(16)};a[16..16+img.len()].copy_from_slice(&img);
 if case==1{nor.partial=true;}if case==2{nor.fail=1;}if case==3{a[16+16]^=1;}if case==4{a[16+15]=9;}if case==9{a[16+4]^=1;}
 let mut called=false;let ok=unsafe{theme_stage_copy::stage_copy(&mut nor,base,n,24,|nor,addr,len|{called=true;assert_eq!(addr,0x1fc010);assert_eq!(len,n as u32);assert_eq!(&nor.mem[..img.len()],&img);std::ptr::write_bytes(base,0x99,4096);if case==6{nor.mem[20]^=1;}if case==7{nor.mem[img.len()-1]^=1;}if case==8{nor.fail=nor.reads+1;}case!=5})};
 assert_eq!(ok,case==0);assert_eq!(called,case==0||case>=5&&case<=8);if case==0{assert_eq!(&a[16..16+img.len()],&img);assert_eq!(nor.erases,(img.len()+4095)/4096);}if case==3||case==4||case==9{assert_eq!(nor.erases,0);assert_eq!(nor.writes,0);}assert_eq!(&a[..16],&[0x5a;16]);assert_eq!(&a[a.len()-16..],&[0x5a;16]);
 }
}}
''')
    obj=tmp_path/'mod.o';flags=['-DKM_CABLE_ONLY'] if key is None else ['-DKM_KEY='+','.join(map(str,key))]
    subprocess.run(['cc','-O2','-ffunction-sections','-fdata-sections',*flags,'-I'+str(K),'-I'+str(ROOT/'c'),'-c',str(K/'k6_mod.c'),'-o',str(obj)],check=True)
    exe=tmp_path/'test';subprocess.run(['rustc','--edition=2021','-O',str(source),'-o',str(exe),'-Clink-arg='+str(obj)],check=True);subprocess.run([str(exe),str(tmp_path/'image0'),str(tmp_path/'image1')],check=True)
