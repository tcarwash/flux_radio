#!/usr/bin/env python3
"""Experimental single-ingress live wire: V2 for every command, including module UI."""
from pathlib import Path
import sys
root=Path(sys.argv[1])/'src'
def replace(s,a,b):
    if s.count(a)!=1:raise SystemExit(f'V2-only: expected one anchor: {a[:120]!r}')
    return s.replace(a,b,1)
p=root/'cps/mod.rs';s=p.read_text()
s=replace(s,'    #[cfg(k6_live_serial)]\n    Live(live::Request),\n','')
a=s.index('        while let Some(byte) = uart::take_byte() {',s.index('impl HostHandshakeDetector'))
b=s.index('        None\n    }',a)
s=s[:a]+'''        while let Some(byte)=uart::take_byte(){
            self.len=if byte==live::MAGIC_V2[self.len]{self.len+1}
                     else if byte==live::MAGIC_V2[0]{1}else{0};
            if self.len==live::MAGIC_V2.len(){self.len=0;return Some(HostHandshake::LiveV2);}
        }
'''+s[b:]
s=replace(s,'pub struct HostHandshakeDetector { tail: [u8; 16], len: usize }','pub struct HostHandshakeDetector { len: usize }')
s=replace(s,'Self { tail: [0; 16], len: 0 }','Self { len: 0 }')
p.write_text(s)
p=root/'main.rs';s=p.read_text()
s=replace(s,'''            #[cfg(k6_live_serial)]
            Some(cps::HostHandshake::Live(req)) => {
                cps::live::dispatch(&mut app, &mut cp.SYST, req);
            }
''','')
p.write_text(s)
p=root/'cps/live.rs';s=p.read_text()
a=s.index('// Use the same *returning* arena stack trampoline')
b=s.index('fn handle(',a)
s=s[:a]+s[b:]
s=replace(s,'''        _=>reply(&req,&[INVALID]),
    }
}

#[inline(never)]
pub fn dispatch_v2''','''        _ if f.payload().is_empty()=>handle(unsafe{&mut *args.app},unsafe{&mut *args.syst},&req),
        _=>reply(&req,&[INVALID]),
    }
}

#[inline(never)]
pub fn dispatch_v2''')
s=replace(s,'| if cfg!(k6_module_remote) {2097152} else {0};','| if cfg!(k6_module_remote) {2097152} else {0} | 8388608;')
a=s.index('// Called only after the detector has consumed the full V2 prefix.')
b=s.index('fn reply_v2(',a)
s=s[:a]+'''// One bounded symbol decoder shared by the foreground and module UI.
// After a malformed body, discard everything until NUL, never dispatch
// an embedded prefix. The foreground timeout remains unchanged.
struct Symbols {n:usize,symbols:usize,acc:u16,bits:u8,bad:bool}
impl Symbols {
    const fn new()->Self{Self{n:6,symbols:0,acc:0,bits:0,bad:false}}
    #[inline(never)]
    fn push(&mut self,raw:&mut [u8],b:u8){
        if self.bad{return;}
        if b&128==0{self.bad=true;return;}
        self.symbols+=1;self.acc|=u16::from(b&127)<<self.bits;self.bits+=7;
        if self.bits>=8{
            if self.n==raw.len(){self.bad=true;return;}
            raw[self.n]=self.acc as u8;self.n+=1;self.acc>>=8;self.bits-=8;
        }
    }
    #[inline(never)]
    fn valid(&self,raw:&[u8])->bool{
        if self.bad || self.acc!=0 || self.n<16 || self.n>raw.len()
            || self.symbols!=((self.n-6)*8+6)/7{return false;}
        let len=u16::from_le_bytes([raw[8],raw[9]]) as usize;
        len<=V2_MAX && self.n==16+len &&
            crc16_xmodem(&raw[..self.n-2])==u16::from_be_bytes([raw[self.n-2],raw[self.n-1]])
    }
}
fn receive_v2()->Option<V2Frame>{
    use crate::hal::uptime;
    let mut f=V2Frame{raw:[0;6+8+V2_MAX+2],n:6};
    f.raw[..6].copy_from_slice(MAGIC_V2);
    let mut d=Symbols::new();let t=uptime::now();
    loop{
        if uptime::now().wrapping_sub(t)>=1000{return None;}
        let Some(b)=uart::take_byte() else{continue;};
        if b==0{break;}
        d.push(&mut f.raw,b);
    }
    if !d.valid(&f.raw){return None;}
    f.n=d.n;Some(f)
}

'''+s[b:]
a=s.index('const CANCEL_RAW:usize=18;')
b=s.index('#[cfg(feature="spilib")]\nstatic mut CANCEL',a)
s=s[:a]+'''const CANCEL_RAW:usize=24; // prefix + header + token + CRC
#[cfg(feature="spilib")]
struct CancelState {
    armed:bool,seq:u8,token:[u8;8],accepted:bool,
    prefix:usize, decoder:Symbols, raw:[u8;CANCEL_RAW],
}
#[cfg(feature="spilib")]
impl CancelState {
    const fn empty()->Self{Self{armed:false,seq:0,token:[0;8],accepted:false,
        prefix:0,decoder:Symbols::new(),raw:[0;CANCEL_RAW]}}
    fn reset_frame(&mut self){self.prefix=0;self.decoder=Symbols::new();}
    fn byte(&mut self,b:u8)->bool{
        if self.prefix<MAGIC_V2.len(){
            self.prefix=if b==MAGIC_V2[self.prefix]{self.prefix+1}
                        else if b==MAGIC_V2[0]{1}else{0};
            if self.prefix==MAGIC_V2.len(){self.raw[..6].copy_from_slice(MAGIC_V2);}
            return false;
        }
        if b!=0{self.decoder.push(&mut self.raw,b);return false;}
        let ok=self.decoder.valid(&self.raw);
        self.prefix=0;
        ok
    }
}
'''+s[b:]
# Reset decoder when beginning each frame, not when returning a validated frame.
s=replace(s,'if self.prefix==MAGIC_V2.len(){self.raw[..6].copy_from_slice(MAGIC_V2);}',
          'if self.prefix==MAGIC_V2.len(){self.decoder=Symbols::new();self.raw[..6].copy_from_slice(MAGIC_V2);}')
a=s.index('fn module_request(b:u8)')
b=s.index('#[cfg(k6_module_remote)]\nfn module_handle_ui',a)
# remove cfg attribute attached to module_request as well
a=s.rindex('#[cfg(k6_module_remote)]',0,a)
s=s[:a]+s[b:]
s=replace(s,'struct ModUi {tail:[u8;14], n:usize, key:u8, at:u16, duration:u16}',
          'struct ModUi {key:u8, at:u16, duration:u16}')
s=replace(s,'ModUi{tail:[0;14],n:0,key:0,at:0,duration:0}','ModUi{key:0,at:0,duration:0}')
s=replace(s,'m.key=0;m.n=0;m.duration=0;','m.key=0;m.duration=0;unsafe{(*core::ptr::addr_of_mut!(CANCEL)).reset_frame();}')
a=s.index('        #[cfg(feature="spilib")]\n        {',s.index('pub fn module_ui_poll(){'))
b=s.index('\n    }\n}',a)
s=s[:a]+'''        let c=unsafe{&mut *core::ptr::addr_of_mut!(CANCEL)};
        if c.byte(b){
            let req=Request{cmd:c.raw[6],seq:c.raw[7],
                arg:u32::from_le_bytes([c.raw[10],c.raw[11],c.raw[12],c.raw[13]])};
            if req.cmd==RUN_CANCEL && c.decoder.n==24 && c.armed && !c.accepted
                && req.seq==c.seq && req.arg==0 && c.raw[14..22]==c.token {
                c.accepted=true;reply(&req,&[OK]);
            }else if c.decoder.n==16{module_handle_ui(req);}
        }'''+s[b:]
# The V1 symbols are now unreferenced. Leave source available in other builds;
# the experimental generated source has no V1 parser or dispatcher.
p.write_text(s)
