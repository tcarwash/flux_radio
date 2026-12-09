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
    if MARK not in s:
        # A low-level WREN veto *and* API-level veto: erase/program
        # opcodes must not be sent, even if an app mistakenly calls them.
        for anchor in (
            '    fn write_enable(&mut self) {',
            '    fn write_page(&mut self, addr: u32, data: &[u8]) {',
            '    pub fn write_bytes(&mut self, addr: u32, data: &[u8]) {',
            '    pub fn erase_sector(&mut self, addr: u32) {',
            '    pub fn erase_chip(&mut self) {',
        ):
            s = replace_once(s, anchor,
                anchor + '\n        #[cfg(k6_fd6818_stock_preserve)]\n'
                '        { return; }\n', anchor)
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
    old = 'else if cfg!(feature = "fd6818b") { 23 } else { 9 },'
    new = ('else if cfg!(feature = "fd6818b") || '
           'cfg!(k6_fd6818_stock_preserve) { 23 } else { 9 },')
    if new not in s:
        s = replace_once(s, old, new, "shared full-Flux module ABI")
        pager.write_text(s)
    buildrs = root / "build.rs"
    s = buildrs.read_text()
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
    print('Applied FD6818 0x4819 guard; NOR read-only; TX blocked; first-boot format suppressed')

if __name__ == '__main__':
    main()
