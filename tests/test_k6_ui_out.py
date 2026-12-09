"""Check the real inherited formatter and Flux UI adapter against Rust formatting."""
from pathlib import Path
import shutil
import subprocess
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
FW=ROOT/'firmware/k6-aura'

def test_ui_out_parity(tmp_path):
    rustc=shutil.which('rustc')
    if not rustc: pytest.skip('rustc unavailable')
    # out.rs is added in its entirety by our pinned Aura patch.
    patch=(FW/'aura-pager.patch').read_text()
    chunk=patch.split('diff --git a/src/out.rs b/src/out.rs\n',1)[1].split('\ndiff --git ',1)[0]
    (tmp_path/'out.rs').write_text('\n'.join(line[1:] for line in chunk.splitlines() if line.startswith('+') and not line.startswith('+++'))+'\n')
    for name in ('ui/standby.rs','ui/boot.rs','ui/designer.rs','ui/fm.rs','app/chanmgr.rs','app/settings_ops.rs','app/input.rs'):
        p=tmp_path/name
        p.parent.mkdir(exist_ok=True)
        p.write_text('write!(w, "D{:03o}{}", code, suffix);\nwrite!(line, "{}dBm +{}", dbm, over).ok();\nwrite!(w, "{:>10}", label);\n')
    command=[sys.executable,str(FW/'apply-ui-out.py'),'--root',str(tmp_path)]
    subprocess.run(command,check=True)
    first=(tmp_path/'out.rs').read_bytes()
    transformed=(tmp_path/'ui/standby.rs').read_text()
    assert 'ui_out!(w, "D{:03o}{}"' in transformed
    assert 'ui_buf_out!(line, "{}dBm +{}"' in transformed
    assert 'write!(w, "{:>10}"' in transformed
    subprocess.run(command,check=True)
    assert (tmp_path/'out.rs').read_bytes()==first
    assert (tmp_path/'ui/standby.rs').read_text()==transformed
    subprocess.run(command+['--restore'],check=True)
    assert 'ui_out!' not in (tmp_path/'ui/standby.rs').read_text()
    # UART is not used by these tests. Test the two sinks and formatting
    # patterns with real Rust core::fmt as the oracle.
    (tmp_path/'main.rs').write_text(r'''
#![allow(dead_code)]
mod hal { pub mod uart {
    pub fn binary_mode()->bool {false}
    pub fn send_byte(_:u8) {}
}}
mod out;
use std::fmt::Write;
struct Buf<const N:usize>{data:[u8;N],len:usize}
impl<const N:usize> Buf<N>{fn new()->Self{Self{data:[0;N],len:0}}}
impl<const N:usize> out::Sink for Buf<N> {
    fn bytes(&mut self,b:&[u8]){
        let n=b.len().min(N-self.len);
        self.data[self.len..self.len+n].copy_from_slice(&b[..n]);self.len+=n;
    }
}
impl<const N:usize> Write for Buf<N>{
    fn write_str(&mut self,s:&str)->std::fmt::Result{
        out::Sink::bytes(self,s.as_bytes());Ok(())
    }
}
macro_rules! parity { ($f:literal $(,$v:expr)*)=>{{
    let expected=format!($f $(,$v)*);
    let mut got=String::new();
    ui_out!(&mut got,$f $(,$v)*).unwrap();
    assert_eq!(got,expected);
    let mut line=Buf::<8>::new();
    let mut reference=Buf::<8>::new();
    ui_buf_out!(line,$f $(,$v)*).unwrap();
    write!(reference,$f $(,$v)*).unwrap();
    assert_eq!(line.len,reference.len);
    assert_eq!(line.data,reference.data);
}}}
#[test] fn formats(){
    for n in 0..=65535u16 {
        parity!("{:#06X}",n);
        parity!("D{:03o}{}",n,if n%2==0{"I"}else{"N"});
        parity!("{}.{:05}",n/1000,n%1000);
        parity!("{}.{:04}",n/1000,n%1000);
        parity!("{}.{:02}V",n/100,n%100);
        parity!("{}dBm +{}",-(n as i32),n);
        parity!("{}dBm S{}",-(n as i32),n%9);
        parity!("{:02}:{:02}",n/60,n%60);
        parity!("CH{:03}",n);
    }
    parity!("ANI {}{}{}",'1','A','#');
    parity!("{}{}*{:02}.{:02}'","-",45i32,3i32,1i32);
    parity!("FLUX {}","20261127");
    parity!("{}","é");
    parity!("{}KB FREE",usize::MAX as u32);
    parity!("{}",i32::MIN);
    parity!("{}",u32::MAX);
    parity!("OFF");
}
#[test] fn failed_writer(){
    struct Bad;
    impl Write for Bad{fn write_str(&mut self,_:&str)->std::fmt::Result{Err(std::fmt::Error)}}
    assert!(ui_out!(&mut Bad,"M{}",999u16).is_err());
}
''')
    subprocess.run([rustc,'--edition=2021','--test','-O',str(tmp_path/'main.rs'),'-o',str(tmp_path/'test')],check=True)
    subprocess.run([str(tmp_path/'test')],check=True)
