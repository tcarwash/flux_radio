// Portable C state; no persistent layout, App pointers or hardware callbacks.
use crate::device::keypad::{KeyEvent,KeyEventKind,KeyId};
#[repr(C)]
pub(super) struct Edit {
    buf:[u8;16],pub(super) kind:u8,width:u8,pub(super) len:u8,pub(super) cursor:u8,
    pending:u8,index:u8,ticks:u8,pub(super) negative:u8,
}
const _:()=assert!(core::mem::size_of::<Edit>()==24);
unsafe extern "C"{
    fn flux_edit_begin(s:*mut Edit,id:u32,initial:*const u8,n:u32,negative:u32);
    fn flux_edit_event(s:*mut Edit,key:u32)->u32;
    fn flux_edit_tick(s:*mut Edit);
    fn flux_edit_value(s:*const Edit)->u32;
    fn flux_edit_display(s:*const Edit,out:*mut u8)->u32;
    fn flux_edit_text(s:*const Edit,out:*mut u8,n:u32);
}
impl Edit {
    pub(super) const fn new()->Self{Self{buf:[0;16],kind:0,width:0,len:0,cursor:0,pending:255,index:0,ticks:0,negative:0}}
    pub(super) fn begin(&mut self,id:u32,initial:&[u8],negative:bool){unsafe{flux_edit_begin(self,id,initial.as_ptr(),initial.len() as u32,negative as u32)}}
    pub(super) fn event(&mut self,ev:KeyEvent)->u32{
        if ev.kind!=KeyEventKind::Single{return 0;}
        let key=if let Some(d)=super::digit_value(ev.key){d as u32}else{match ev.key{KeyId::Up=>10,KeyId::Down=>11,KeyId::Menu=>12,KeyId::Exit=>13,KeyId::Asterisk=>14,_=>15}};
        unsafe{flux_edit_event(self,key)}
    }
    pub(super) fn tick(&mut self){unsafe{flux_edit_tick(self)}}
    pub(super) fn value(&self)->u32{unsafe{flux_edit_value(self)}}
    pub(super) fn text(&self,out:&mut [u8]){unsafe{flux_edit_text(self,out.as_mut_ptr(),out.len() as u32)}}
    #[inline(never)]
    pub(super) fn display(&self,w:&mut dyn core::fmt::Write){
        let mut out=[0u8;16];let n=unsafe{flux_edit_display(self,out.as_mut_ptr())} as usize;
        if n<=out.len(){for &b in &out[..n]{let _=w.write_char(b as char);}}
    }
}
