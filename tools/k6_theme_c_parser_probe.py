#!/usr/bin/env python3
"""Apply an opt-in C K6T parser to an isolated Aura/Cortex-M0 build copy.

Only changes the generated copy. Keeps the native renderer, theme assets,
widget format and API27 ABI intact. Not a physical firmware release.
"""
from pathlib import Path
import argparse
import subprocess

ROOT=Path(__file__).resolve().parents[1]
RUST=r'''
// C-backed Designer metadata probe (feature-flagged): the reader does not
// access SPI directly; the existing app-controlled KUL2 object read validates
// all addresses and object lengths. No module ABI and no writable globals.
#[cfg(k6_theme_c_parser)]
#[repr(C)]
#[derive(Default,Clone,Copy)]
struct K6ThemeLayerC { kind:u8, offset:u16, len:u16 }
#[cfg(k6_theme_c_parser)]
#[repr(C)]
#[derive(Default,Clone,Copy)]
struct K6ThemeResultC {
    flags:u8,font:u8,inset:u8,meter:u8,splash:u8,
    logo_offset:u16,name_offset:u16,
    name_len:u8,marker:[u8;8],
    meter_offset:u16,battery_offset:u16,
    layers:[K6ThemeLayerC;3],
    flat_offset:u16,separate_names:u8,font_offset:u16,
}
#[cfg(k6_theme_c_parser)]
extern "C" {
    fn k6theme_open(
        read: unsafe extern "C" fn(*mut core::ffi::c_void,u16,*mut u8,u16)->i32,
        ctx: *mut core::ffi::c_void,
        out: *mut K6ThemeResultC,
    )->i32;
}
#[cfg(k6_theme_c_parser)]
unsafe extern "C" fn k6theme_callback(ctx:*mut core::ffi::c_void,
    off:u16, dst:*mut u8,n:u16)->i32 {
    if ctx.is_null() || dst.is_null() || n==0 {return 0;}
    // The local is an ordinary sized reference to a Rust trait object.
    // Only this synchronous callback can inspect it; C retains no pointer.
    let rd=unsafe{&mut *(ctx as *mut &mut dyn FnMut(u16,&mut [u8])->bool)};
    let out=unsafe{core::slice::from_raw_parts_mut(dst,n as usize)};
    if rd(off,out) {1} else {0}
}
#[cfg(k6_theme_c_parser)]
pub fn open(read:&mut dyn FnMut(u16,&mut [u8])->bool)->Option<Theme>{
    let mut out=K6ThemeResultC::default();
    let mut callback=read;
    let ok=unsafe{k6theme_open(k6theme_callback,
        (&mut callback as *mut &mut dyn FnMut(u16,&mut [u8])->bool).cast(),
        &mut out)};
    if ok!=1{return None;}
    Some(Theme{
        flags:out.flags,font:out.font,inset:out.inset,meter:out.meter,
        splash:out.splash,logo_offset:out.logo_offset,
        name_offset:out.name_offset,name_len:out.name_len,
        marker:out.marker,meter_offset:out.meter_offset,
        battery_offset:out.battery_offset,
        layers:[
            Layer{kind:out.layers[0].kind,offset:out.layers[0].offset,len:out.layers[0].len},
            Layer{kind:out.layers[1].kind,offset:out.layers[1].offset,len:out.layers[1].len},
            Layer{kind:out.layers[2].kind,offset:out.layers[2].offset,len:out.layers[2].len},
        ],flat_offset:out.flat_offset,
        separate_names:out.separate_names!=0,font_offset:out.font_offset,
    })
}
'''

def apply(work:Path):
    work=work.resolve()
    if not work.name.startswith('aura-designer-spi-parser-copy-'):
        raise ValueError('isolated generated copy required')
    src=work/'src/ui/theme_reader.rs'
    pg=work/'src/app/pager.rs'
    lib=work/'lib/libsotto_k6.a'
    if not (src.is_file() and pg.is_file() and lib.is_file()):
        raise ValueError('missing copied renderer and resident')
    if '#[link_name = "K6_SHARED_RESIDENT"]' not in pg.read_text():
        raise ValueError('API27 owner not yet integrated')
    code=src.read_text()
    anchor='#[inline(never)]\npub fn open(read: &mut dyn FnMut(u16, &mut [u8]) -> bool) -> Option<Theme> {'
    if code.count(anchor)!=1 or 'K6ThemeResultC' in code:
        raise ValueError('original parser anchor missing / overlay already applied')
    src.write_text(code.replace(anchor,RUST+'\n#[cfg(not(k6_theme_c_parser))]\n'+anchor,1))
    obj=work/'lib/k6_theme_parser.o'
    subprocess.run(['clang','--target=thumbv6m-none-eabi','-mcpu=cortex-m0',
      '-mthumb','-Oz','-ffreestanding','-fno-builtin','-ffunction-sections',
      '-fdata-sections','-Wall','-Wextra','-Werror','-c',
      str(ROOT/'c/k6/mod/k6_theme_parser.c'),'-o',str(obj)],check=True)
    subprocess.run(['llvm-ar','r',str(lib),str(obj)],check=True)
    subprocess.run(['llvm-ar','s',str(lib)],check=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('copy',type=Path)
    apply(parser.parse_args().copy)
    print('isolated C parser linked (enable with --cfg k6_theme_c_parser)')
