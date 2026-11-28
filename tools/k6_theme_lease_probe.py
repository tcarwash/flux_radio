#!/usr/bin/env python3
"""Bench-only, opt-in theme-scoped read lease in an isolated Aura firmware copy.

Authenticated action 36, signed K6M code in fixed slot 30 and exact module
name are necessary but not enough to widen any module's ordinary SPI read
capabilities. The host must also validate the *selected* K6T object. Only
that physical byte extent is permitted, and only until this module exits.

This script refuses normal build trees. It DOES NOT touch module ABI levels,
API28-31, Sotto source, or installed radio firmware.
"""
from __future__ import annotations
import argparse
from pathlib import Path

def once(s:str,old:str,new:str)->str:
    if s.count(old)!=1:raise ValueError(f"anchor count {s.count(old)}: {old[:100]!r}")
    return s.replace(old,new,1)

def apply(work:Path):
    work=work.resolve()
    if work.name!="aura-theme-lease-copy-20261128":
        raise ValueError("refusing outside approved isolated Aura copy")
    p=work/"src/app/pager.rs"
    if not p.is_file() or not (work/"src/ui/designer.rs").is_file():
        raise ValueError("missing generated Aura source")
    s=p.read_text()
    if "DESIGNER_LEASE_NEXT" in s:
        raise ValueError("already patched")
    if "k6_shared_vfo_badge" not in (work/"src/ui/standby.rs").read_text():
        raise ValueError("must start from guarded shared VFO badge firmware")
    auth=r'''
// Theme-scoped SPI access experiment (opt-in; never a normal fl_read grant).
// A signed action 36 in slot 30, launched through the native key-binding path,
// is the only caller that can receive this 12-byte manifest.
#[cfg(k6_theme_read_lease)]
static mut DESIGNER_LEASE_NEXT: Option<(u32,u16,u8)> = None;
#[cfg(k6_theme_read_lease)]
#[inline(never)]
fn designer_lease_for_action(app:&mut App, module_slot:u8, action:u8)->Option<(u32,u16,u8)> {
    if module_slot!=30 || action!=36 || app.is_transmitting() ||
        unsafe { mod_power_off_requested() } { return None; }
    // kl_load_action has authenticated K6M, checked the registered action
    // and populated the arena before this is called. Pin the module name:
    // ordinary signed modules may not acquire the lease by selecting a slot.
    let m=arena::base();
    let name=unsafe{core::slice::from_raw_parts(m.add(16),16)};
    if name!=b"K6NMDESIGNER SPI" {return None;}
    let selection=app.settings().theme_selection;
    if selection<2 || selection>33 {return None;}
    let id=selection-2;
    if id>8 && id<16 {return None;} // reserved code/deck slots
    let (base,extent)=app.designer_location(u32::from(id))?;
    if base<0x110000 || base>=0x190000 || extent<35 {return None;}
    let mut head=[0u8;12];
    if !app.designer_read(base,&mut head) || &head[..3]!=b"K6T" ||
        !(6..=9).contains(&head[3]) || head[6]!=1 || head[7]!=0 {return None;}
    let payload=u16::from_le_bytes([head[4],head[5]]) as u32 + 12;
    if payload<35 || payload>8192 || payload>extent || payload>0x190000-base {
        return None;
    }
    // The reader performs CRC, widget/layer structure and source validation,
    // not just a magic match. Leave native Designer in place on this bench.
    crate::ui::designer::open_theme(app,u32::from(id))?;
    Some((base,payload as u16,id))
}
'''
    s=once(s,"struct ModCtx {",auth+"\nstruct ModCtx {")
    s=once(s,"    scratch: usize,\n    stack_from_arena: bool,",
        "    scratch: usize,\n    #[cfg(k6_theme_read_lease)]\n    designer_lease_base: u32,\n    #[cfg(k6_theme_read_lease)]\n    designer_lease_len: u16,\n    stack_from_arena: bool,")
    s=once(s,"    scratch: 0,\n    stack_from_arena: false,",
        "    scratch: 0,\n    #[cfg(k6_theme_read_lease)]\n    designer_lease_base: 0,\n    #[cfg(k6_theme_read_lease)]\n    designer_lease_len: 0,\n    stack_from_arena: false,")
    s=once(s,"fn run_module(app: &mut App, syst: &mut SYST) {\n    let st =",
        "fn run_module(app: &mut App, syst: &mut SYST) {\n    #[cfg(k6_theme_read_lease)]\n    let lease=unsafe{core::ptr::replace(core::ptr::addr_of_mut!(DESIGNER_LEASE_NEXT),None)};\n    let st =")
    s=once(s,"            scratch,\n            #[cfg(feature = \"blowfang-host\")]",
        "            scratch,\n            #[cfg(k6_theme_read_lease)]\n            designer_lease_base: 0,\n            #[cfg(k6_theme_read_lease)]\n            designer_lease_len: 0,\n            #[cfg(feature = \"blowfang-host\")]")
    s=once(s,"    mod_screen_clear();\n    #[cfg(feature = \"blowfang-host\")]\n    unsafe { refresh_mod_lcd(); }",
        r'''    #[cfg(k6_theme_read_lease)]
    if scratch_end().saturating_sub(scratch)>=12 {
        // Never let an unrelated module inherit a stale locator from the
        // previous call, even when its K6M code reuses the same arena.
        let b=unsafe{core::slice::from_raw_parts_mut(scratch as *mut u8,12)};
        b[..4].fill(0);
        if let Some((base,len,id))=lease {
            // Only the authenticated helper sees a manifest. This scratch
            // pointer comes from the verified K6M code+tag bounds in arena.
            b[..4].copy_from_slice(b"K6TL");
            b[4]=1;b[5]=id;
            b[6..8].copy_from_slice(&len.to_le_bytes());
            b[8..12].copy_from_slice(&base.to_le_bytes());
            unsafe {
                (*core::ptr::addr_of_mut!(MOD_CTX)).designer_lease_base=base;
                (*core::ptr::addr_of_mut!(MOD_CTX)).designer_lease_len=len;
            }
        }
    }
    mod_screen_clear();
    #[cfg(feature = "blowfang-host")]
    unsafe { refresh_mod_lcd(); }''')
    s=once(s,"    rx_led(false); // or the LED lit\n    mod_screen_clear();",
        "    #[cfg(k6_theme_read_lease)]\n    unsafe { (*core::ptr::addr_of_mut!(MOD_CTX)).designer_lease_len=0; }\n    rx_led(false); // or the LED lit\n    mod_screen_clear();")
    s=once(s,"    if buf.is_null() || !live || addr < 0x190000 || addr >= 0x200000 || n > 0x200000 - addr {\n        return -1;\n    }",
        r'''    #[cfg(not(k6_theme_read_lease))]
    if buf.is_null() || !live || addr < 0x190000 || addr >= 0x200000 || n > 0x200000 - addr {
        return -1;
    }
    #[cfg(k6_theme_read_lease)]
    if buf.is_null() || !live || n==0 || addr>=0x200000 || n>0x200000-addr {
        return -1;
    }
    #[cfg(k6_theme_read_lease)]
    if addr<0x190000 {
        let c=unsafe{&*core::ptr::addr_of!(MOD_CTX)};
        let allowed=c.designer_lease_len!=0 && !c.tx &&
            !unsafe{mod_power_off_requested()} &&
            addr>=c.designer_lease_base &&
            addr-c.designer_lease_base<=u32::from(c.designer_lease_len) &&
            n<=u32::from(c.designer_lease_len)-(addr-c.designer_lease_base);
        if !allowed {return -1;}
    }
''')
    s=once(s,"unsafe extern \"C\" fn mod_tx_on(max_ms: u32) -> i32 {\n    let (live, tx, tone_active, hz) =",
        "unsafe extern \"C\" fn mod_tx_on(max_ms: u32) -> i32 {\n    #[cfg(k6_theme_read_lease)]\n    if unsafe{(*core::ptr::addr_of!(MOD_CTX)).designer_lease_len}!=0 {return -1;}\n    let (live, tx, tone_active, hz) =")
    s=once(s,"fn lib_run(app: &mut App, syst: &mut SYST, mut n: u8) {\n",
        "fn lib_run(app: &mut App, syst: &mut SYST, mut n: u8) {\n    #[cfg(k6_theme_read_lease)]\n    unsafe { DESIGNER_LEASE_NEXT=None; }\n")
    s=once(s,"        run_module(app, syst);\n        #[cfg(all(k6_packet_mailbox, feature = \"spilib\"))]",
        r'''        #[cfg(k6_theme_read_lease)]
        unsafe { DESIGNER_LEASE_NEXT=designer_lease_for_action(app,n,action); }
        run_module(app, syst);
        #[cfg(all(k6_packet_mailbox, feature = "spilib"))]''')
    s=once(s,"pub(super) fn cable_begin() {\n    unsafe { ffi::km_cable_begin() };",
        "pub(super) fn cable_begin() {\n    #[cfg(k6_theme_read_lease)]\n    unsafe { DESIGNER_LEASE_NEXT=None; (*core::ptr::addr_of_mut!(MOD_CTX)).designer_lease_len=0; }\n    unsafe { ffi::km_cable_begin() };")
    p.write_text(s)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('copy',type=Path)
    apply(ap.parse_args().copy)
    print("opt-in designer scoped lease overlay added")
