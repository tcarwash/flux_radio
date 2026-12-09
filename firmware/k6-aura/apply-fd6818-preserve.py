#!/usr/bin/env python3
"""Protect original FD6818 factory SPI content in the full Flux test build.

Runs exclusively on the generated *copy* of the full Aura/Flux host. It is
fail-closed: every expected patch anchor must exist, and new additions must
be reviewed before moving beyond the bench-safe read-only profile.
"""
from __future__ import annotations
import argparse
from pathlib import Path

MARK = "k6_fd6818_stock_preserve"

def replace_once(src: str, old: str, new: str, label: str) -> str:
    if src.count(old) != 1:
        raise ValueError(f"{label}: expected exactly one anchor, got {src.count(old)}")
    return src.replace(old, new, 1)

def apply(root: Path) -> None:
    if not (root / "src/main.rs").is_file():
        raise ValueError("full Flux host source checkout required")
    # Never patch an original checkout or an arbitrary directory.
    if root.name != "aura-fd6818b-port" or root.parent.name != "build":
        raise ValueError("refusing to patch non-staging source")
    main = root / "src/main.rs"
    s = main.read_text()
    if MARK not in s:
        s = replace_once(s,
            '    rfic.init(&mut cp.SYST);',
            '''    if cfg!(k6_fd6818_stock_preserve) && chip_id != 0x4819 {
        dln!(dbg, "FD6818 ID MISMATCH — RF NOT INITIALIZED");
        loop { delay::ms(&mut cp.SYST, 100); }
    }
    rfic.init(&mut cp.SYST);''',
            "physical chip ID gate")
        s = replace_once(s, '    if !storage.is_first_boot_done() {',
                         '    if !cfg!(k6_fd6818_stock_preserve) && !storage.is_first_boot_done() {',
                         "stock first-boot erase gate")
        main.write_text(s)
    nor = root / "src/drivers/norflash.rs"
    s = nor.read_text()
    if 'fn fd6818_flux_library_addr(' not in s:
        # The library spans 0x110000..0x190000. A compile-time opt-in
        # allows those sectors ONLY. RF calibration at 0x00F000 and the
        # special 0x10F000 calibration sector cannot be touched.
        helper='''
#[cfg(k6_fd6818_stock_preserve)]
fn fd6818_flux_library_addr(addr: u32, bytes: u32) -> bool {
    addr >= 0x11_0000 && bytes > 0 && bytes <= 0x19_0000u32.saturating_sub(addr)
}
'''
        s=replace_once(s, 'pub struct NorFlash', helper + '\npub struct NorFlash', 'library allowlist')
        old='#[cfg(k6_fd6818_stock_preserve)]\n        { return; }'
        # On the original-chip research target, WREN exists only for
        # validated region writes; the address checks are at callsites.
        s=replace_once(s, '    fn write_enable(&mut self) {',
            '    fn write_enable(&mut self) {\n'
            '        #[cfg(all(k6_fd6818_stock_preserve, not(k6_fd6818_flux_storage)))]\n'
            '        { return; }', 'write-enable locked unless Flux storage opt-in')
        for anchor, lengthexpr in (
           ('    fn write_page(&mut self, addr: u32, data: &[u8]) {', 'data.len() as u32'),
           ('    pub fn write_bytes(&mut self, addr: u32, data: &[u8]) {', 'data.len() as u32'),
           ('    pub fn erase_sector(&mut self, addr: u32) {', 'SECTOR_SIZE'),
        ):
            new = (anchor+'\n        #[cfg(k6_fd6818_stock_preserve)]\n'
                   '        { if !cfg!(k6_fd6818_flux_storage) || '
                   '!' + f'fd6818_flux_library_addr(addr, {lengthexpr})' + ' { return; } }')
            s=replace_once(s, anchor, new, anchor)
        anchor='    pub fn erase_chip(&mut self) {'
        s=replace_once(s, anchor, anchor+'\n        #[cfg(k6_fd6818_stock_preserve)]\n        { return; }', 'whole chip erase forbidden')
        nor.write_text(s)
    # The build reuses a generated Aura worktree across profiles. Older
    # iterations may retain the original unconditional read-only returns
    # alongside the new allowlist. Remove ONLY those stale returns; keep
    # the unconditional whole-chip erase guard.
    s = nor.read_text()
    if 'fn fd6818_flux_library_addr(' in s:
        old='''        #[cfg(k6_fd6818_stock_preserve)]
        { return; }
'''
        # write_enable + the three address-checked methods; erase_chip
        # intentionally keeps its read-only return.
        start=s.index('    fn write_enable(&mut self) {')
        end=s.index('    pub fn erase_chip(&mut self) {',start)
        sub=s[start:end]
        if sub.count(old)>4:
            raise ValueError('unexpected extra legacy NOR guards')
        sub=sub.replace(old, '')
        s=s[:start]+sub+s[end:]
        nor.write_text(s)
    radio = root / "src/device/radio.rs"
    s = radio.read_text()
    if MARK not in s:
        for anchor in (
            '    pub fn enter_tx(&mut self, syst: &mut SYST) -> bool {',
            '    pub fn enter_tx_keyed(&mut self, syst: &mut SYST) -> bool {',
        ):
            s = replace_once(s, anchor, anchor +
               '\n        #[cfg(k6_fd6818_stock_preserve)]\n'
               '        { return false; }\n', anchor)
        for anchor in (
            '    ) {\n        self.fd6818.set_frequency_hz(syst, freq_hz);',
            '    ) {\n        crate::hal::txdog::keyed_for(330_000);',
        ):
            s = replace_once(s, anchor, anchor.replace(
                ') {', ') {\n        #[cfg(k6_fd6818_stock_preserve)]\n        { return; }', 1), anchor)
        radio.write_text(s)
    # Application module ABI is shared between the K6 chip variants.
    # The old Aura fallback value 9 was a version of the OLD host,
    # not a property of the original FD6818 silicon.
    pager = root / "src/app/pager.rs"
    s = pager.read_text()
    # Different Aura patch sequences can nest the API-23 fallback in the
    # conditional API-24 FSK expression. Support both exact known shapes,
    # preserving the API level of every existing FD6818B profile.
    known = (
      ('else if cfg!(feature = "fd6818b") { 23 } else { 9 },',
       'else if cfg!(feature = "fd6818b") || cfg!(k6_fd6818_stock_preserve) { 23 } else { 9 },'),
      ('else { if cfg!(feature = "fd6818b") { 23 } else { 9 } },',
       'else { if cfg!(feature = "fd6818b") || cfg!(k6_fd6818_stock_preserve) { 23 } else { 9 } },'),
    )
    if not any(right in s for _,right in known):
        matching=[(left,right) for left,right in known if left in s]
        if len(matching)!=1:
            raise ValueError('shared full-Flux module ABI: unknown generated host ABI expression')
        left,right=matching[0]
        s=replace_once(s,left,right,"shared full-Flux module ABI")
        pager.write_text(s)
    # By the owner's explicit Flux-only conversion decision, create a KUL2
    # directory on the first boot of the opt-in storage image. It erases ONLY
    # 0x110000 and 0x111000 to replace old voice-prompt bytes with the
    # double-buffered Flux directory. Module data sectors are erased on
    # demand by the existing KUL2 allocator; no other NOR is modified.
    if (root / "src/app/pager.rs").is_file():
        pager = root / "src/app/pager.rs"
        src = pager.read_text()
        if 'fn fd6818_initialize_flux_library' not in src:
            src += '''
// One-time original-FD6818 factory-to-Flux library conversion.
// Not included in the default read-only research profile.
#[cfg(all(feature = "spilib", k6_user_store, k6_fd6818_flux_storage))]
#[inline(never)]
pub(crate) fn fd6818_initialize_flux_library(app: &mut App) {
    #[repr(C)]
    struct Dir { bytes: [u8; 1036], copy: u32 }
    unsafe extern "C" {
        fn ku_open(d: *mut Dir, fl: *const ffi::KlFlash) -> i32;
        fn ku_format(d: *mut Dir, fl: *const ffi::KlFlash) -> i32;
    }
    let mut dir = Dir { bytes: [0; 1036], copy: 0 };
    unsafe {
        CB_NOR = &mut app.storage.norflash as *mut _;
        LIB_WRITE = !app.is_transmitting();
        let state = ku_open(&mut dir, &LIB_FL);
        if state != 0 && LIB_WRITE {
            // A power-interrupted or damaged KUL2 directory is *not* the
            // factory image. Never erase it automatically: leave both
            // copies intact for host-side KUL2 recovery.
            let mut head_a = [0u8; 4];
            let mut head_b = [0u8; 4];
            app.storage.norflash.read_bytes(0x11_0000, &mut head_a);
            app.storage.norflash.read_bytes(0x11_1000, &mut head_b);
            if head_a == *b"KUL2" || head_b == *b"KUL2" {
                rl!("K6 FD6818 KUL2 recovery needed; refusing autoformat");
            } else {
                let installed = ku_format(&mut dir, &LIB_FL);
                rl!("K6 FD6818 FLUX KUL2 format result={} previous={}", installed, state);
            }
        } else {
            rl!("K6 FD6818 FLUX KUL2 open={} (zero means existing)", state);
        }
        LIB_WRITE = false;
    }
}
'''
            pager.write_text(src)
        # Also migrate a previously generated (persistent) source checkout.
        # The old function autoformatted even a damaged KUL2 directory; never
        # retain that behavior when an incremental build reuses the source.
        src = pager.read_text()
        old_block='''
        if state != 0 && LIB_WRITE {
            let installed = ku_format(&mut dir, &LIB_FL);
            rl!("K6 FD6818 FLUX KUL2 format result={} previous={}", installed, state);
        } else {
'''
        new_block='''
        if state != 0 && LIB_WRITE {
            // Interrupted KUL2 commits must be recovered, not reformatted.
            let mut head_a = [0u8; 4];
            let mut head_b = [0u8; 4];
            app.storage.norflash.read_bytes(0x11_0000, &mut head_a);
            app.storage.norflash.read_bytes(0x11_1000, &mut head_b);
            if head_a == *b"KUL2" || head_b == *b"KUL2" {
                rl!("K6 FD6818 KUL2 recovery needed; refusing autoformat");
            } else {
                let installed = ku_format(&mut dir, &LIB_FL);
                rl!("K6 FD6818 FLUX KUL2 format result={} previous={}", installed, state);
            }
        } else {
'''
        if old_block in src:
            src = replace_once(src, old_block, new_block,
                               "upgrade generated KUL2 boot recovery guard")
            pager.write_text(src)
    main = root / "src/main.rs"
    src = main.read_text()
    anchor='    app::pager::prepare_host_stack();'
    marker='    #[cfg(all(k6_user_store, k6_fd6818_flux_storage))]\n    app::pager::fd6818_initialize_flux_library(app);'
    if marker not in src:
        src=replace_once(src,anchor,anchor+'\n'+marker, 'startup KUL2 initialization')
        main.write_text(src)
    buildrs = root / "build.rs"
    s = buildrs.read_text()
    if 'cargo:rustc-check-cfg=cfg(k6_fd6818_flux_storage)' not in s:
        s=replace_once(s,'fn main() {',
          'fn main() {\n    println!("cargo:rustc-check-cfg=cfg(k6_fd6818_flux_storage)");',
          'Cargo cfg storage registration')
    if 'cargo:rustc-check-cfg=cfg(k6_fd6818_stock_preserve)' not in s:
        s=replace_once(s, 'fn main() {',
            'fn main() {\n    println!("cargo:rustc-check-cfg=cfg(k6_fd6818_stock_preserve)");',
            "Cargo cfg registration")
        buildrs.write_text(s)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    args=parser.parse_args()
    apply(args.source.resolve())
    print('Applied FD6818 0x4819 guard; NOR library-range whitelist opt-in; TX blocked; first-boot legacy format suppressed')

if __name__ == '__main__':
    main()
