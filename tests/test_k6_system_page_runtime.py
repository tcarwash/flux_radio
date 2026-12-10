"""Exercise the actual Rust checked reader with the production C validator."""
from pathlib import Path
import subprocess
import shutil
import os
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
K=ROOT/'c/k6';AURA=ROOT/'firmware/k6-aura'

@pytest.mark.skipif(not shutil.which('rustc'),reason='native rustc unavailable')
def test_actual_shared_loader(tmp_path):
    src=tmp_path/'main.rs'
    src.write_text('''
#[path="'''+str(AURA/'system-page-runtime.rs')+'''"] mod system_page_runtime;
#[no_mangle] static k6_build_id:[u8;8]=*b"fft-test";
const BASE:u32=0x19c000;const PAYLOAD:u32=BASE+4096;
struct Nor{bank:Vec<u8>,reads:Vec<(u32,usize)>,fail:usize}
impl Nor{
 fn read_bytes_checked(&mut self,a:u32,b:&mut [u8])->bool{
  self.reads.push((a,b.len()));
  if self.reads.len()==self.fail {if !b.is_empty(){b[0]=0;} return false;}
  let Some(off)=a.checked_sub(BASE) else{return false;};
  let Some(s)=self.bank.get(off as usize..off as usize+b.len()) else{return false;};
  b.copy_from_slice(s);true
 }
}
struct Storage{norflash:Nor} struct App{storage:Storage}
impl App{fn storage_mut(&mut self)->&mut Storage{&mut self.storage}}
#[repr(align(4))] struct Aligned([u8;2048]);
fn crc(b:&[u8])->u32{let mut c=0xffffffffu32;for x in b{c^=*x as u32;for _ in 0..8{c=(c>>1)^if c&1!=0{0xedb88320}else{0};}}!c}
fn page(dst:u32)->Vec<u8>{
 let mut b=vec![0;38];b[0..4].copy_from_slice(b"K6S\\x01");b[4..6].copy_from_slice(&22u16.to_le_bytes());b[12]=1;b[13]=3;
 b[16..20].copy_from_slice(&0x0115504bu32.to_le_bytes());b[20..24].copy_from_slice(&(dst+16).to_le_bytes());
 b[24..28].copy_from_slice(&(dst+29).to_le_bytes());b[28..30].copy_from_slice(&[0x70,0x47]);b[30..38].copy_from_slice(&k6_build_id);
 let c=crc(&b);b.extend_from_slice(&c.to_le_bytes());b.extend_from_slice(&(!c).to_le_bytes());b
}
fn app(page:&[u8])->App{let mut b=vec![255;0x64000];b[..4].copy_from_slice(b"KSD1");b[4..12].copy_from_slice(&k6_build_id);let i=16+8*21;b[i..i+4].copy_from_slice(&PAYLOAD.to_le_bytes());b[i+4..i+8].copy_from_slice(&(page.len() as u32).to_le_bytes());b[4096..4096+page.len()].copy_from_slice(page);App{storage:Storage{norflash:Nor{bank:b,reads:vec![],fail:0}}}}
fn main(){
 let mut dst=Aligned([0xaa;2048]);let p=page(dst.0.as_ptr() as usize as u32);
 let mut a=app(&p);assert_eq!(system_page_runtime::load(&mut a,&mut dst.0,21,1),22);assert_eq!(&dst.0[..p.len()],&p);assert_eq!(a.storage.norflash.reads,vec![(BASE,12),(BASE+16+8*21,8),(PAYLOAD,46)]);assert!(dst.0[p.len()..].iter().all(|&v|v==0xaa));
 for fail in 1..=3{let mut a=app(&p);a.storage.norflash.fail=fail;assert!(system_page_runtime::load(&mut a,&mut dst.0,21,1)<0);assert_eq!(a.storage.norflash.reads.len(),fail);}
 for case in 0..5{let mut a=app(&p);match case{0=>a.storage.norflash.bank[4]^=1,1=>a.storage.norflash.bank[16+8*21]^=1,2=>a.storage.norflash.bank[4096+28]^=1,3=>a.storage.norflash.bank[4096+20]^=4,_=>a.storage.norflash.bank[16+8*21+4..16+8*21+8].copy_from_slice(&4096u32.to_le_bytes())};assert!(system_page_runtime::load(&mut a,&mut dst.0,21,1)<0);}
 for address in [0x1fc000u32,0x1fbffcu32]{let mut a=app(&p);a.storage.norflash.bank[16+8*21..20+8*21].copy_from_slice(&address.to_le_bytes());assert!(system_page_runtime::load(&mut a,&mut dst.0,21,1)<0);assert_eq!(a.storage.norflash.reads.len(),2);}
 let mut a=app(&p);assert!(system_page_runtime::load(&mut a,&mut dst.0,256,1)<0);assert!(a.storage.norflash.reads.is_empty());
 assert!(system_page_runtime::load(&mut a,&mut dst.0[1..],21,1)<0);assert!(a.storage.norflash.reads.is_empty());
 assert!(system_page_runtime::load(&mut a,&mut dst.0[..44],21,1)<0);assert_eq!(a.storage.norflash.reads.len(),2);
}
''')
    objs=[]
    for unit in ('system_page','k6_mod'):
        o=tmp_path/(unit+'.o');objs.append(o)
        subprocess.run(['cc','-O2','-ffunction-sections','-fdata-sections','-DKM_CABLE_ONLY','-I'+str(K),'-I'+str(ROOT/'c'),'-c',str(K/(unit+'.c')),'-o',str(o)],check=True)
    exe=tmp_path/'loader-test'
    subprocess.run(['rustc','--edition=2021','-O',str(src),'-o',str(exe),*['-Clink-arg='+str(o) for o in objs]],check=True)
    subprocess.run([str(exe)],check=True)


def test_research_profile_never_emits_installable_binary():
    builder=(AURA/'build-fd6818b.sh').read_text()
    guard='FFT system-page research link:'
    assert builder.index(guard)<builder.index('llvm-objcopy -O binary "$ELF"')
    assert 'exit 1' in builder[builder.index(guard):builder.index('llvm-objcopy -O binary "$ELF"')]
    overlay=(AURA/'apply-system-page-runtime.py').read_text()
    assert 'super::system_page_runtime::registered(app,21,1)' in overlay
    assert 'km_reset' not in (AURA/'system-page-runtime.rs').read_text()
    scan=(AURA/'apply-scan-dsp-api.py').read_text()
    assert 'if rc!=0{return rc;}' in scan and scan.index('if rc!=0{return rc;}')<scan.index('km_call_host_stack(scan_fft_on_stack')


def test_page_profile_is_not_catalog_admitted():
    env={**os.environ,'K6_SCAN_FFT_PAGE':'1','K6_SCAN_DSP':'0'}
    p=subprocess.run([sys.executable,str(ROOT/'tools/k6_pack_build.py'),'base'],env=env,capture_output=True,text=True)
    assert p.returncode!=0 and 'FFT system page is link-test-only' in p.stderr
