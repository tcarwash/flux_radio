#!/usr/bin/env python3
"""Losslessly PackBits-compress only the built-in Flux boot raster, opt-in.

Source must be the 1,024-byte page-major splash and destination the pinned
generated Aura checkout. Decode a single 128-byte LCD page on the stack;
custom SPI boot logos and all user theme data remain unmodified.
"""
from pathlib import Path
import sys

ORIGINAL = '    draw_logo(lcd, include_bytes!("flux_boot.bin"));'
REPLACEMENT = '''    // Compile-time-verified PackBits raster, decoded one LCD page at a
    // time. Exactly the original pixel/page order, with no 1-KiB stack.
    let compressed = include_bytes!("flux_boot_packbits.bin");
    let mut src = 0usize;
    let mut run = 0u8;
    let mut is_repeat = false;
    let mut repeated = 0u8;
    clear(lcd);
    for pg in 0..8usize {
        let mut row = [0u8; 128];
        for out in row.iter_mut() {
            if run == 0 {
                let token = compressed[src];
                src += 1;
                run = (token & 127) + 1;
                is_repeat = token & 128 != 0;
                if is_repeat {
                    repeated = compressed[src];
                    src += 1;
                }
            }
            *out = if is_repeat {
                repeated
            } else {
                let v = compressed[src];
                src += 1;
                v
            };
            run -= 1;
        }
        draw_bitmap_page(lcd, &row, pg);
    }'''

def encode(data:bytes) -> bytes:
    out=bytearray()
    i=0
    while i<len(data):
        r=1
        while i+r<len(data) and data[i+r]==data[i] and r<128:
            r+=1
        if r>=3:
            out.extend((127+r,data[i]))
            i+=r
            continue
        start=i
        i+=r
        while i<len(data) and i-start<128:
            run=1
            while i+run<len(data) and data[i+run]==data[i] and run<128:
                run+=1
            if run>=3:break
            i+=min(run,128-(i-start))
        out.append(i-start-1)
        out.extend(data[start:i])
    return bytes(out)

def decode(data:bytes) -> bytes:
    out=bytearray()
    at=0
    while at<len(data):
        tag=data[at];at+=1
        count=(tag&127)+1
        if tag&128:
            out.extend(data[at:at+1]*count);at+=1
        else:
            out.extend(data[at:at+count]);at+=count
    return bytes(out)

def apply(root:Path) -> None:
    if root.name!="aura-fd6818b-port" or root.parent.name!="build":
        raise ValueError("Only the pinned generated Aura checkout can be patched")
    boot=root/"src/ui/boot.rs"
    raw=(root/"src/ui/flux_boot.bin").read_bytes()
    if len(raw)!=1024:
        raise ValueError("Unexpected raster: expected 1,024 bytes")
    packed=encode(raw)
    if decode(packed)!=raw:
        raise ValueError("Non-lossless bitmap compression")
    if len(packed)>700:
        raise ValueError("Poorly compressible raster")
    s=boot.read_text()
    if "fn draw_bitmap_page<" not in s:
        raise ValueError("PackBits requires the common bitmap-page renderer")
    if s.count(ORIGINAL)==1:
        s=s.replace(ORIGINAL,REPLACEMENT,1)
    elif s.count('include_bytes!("flux_boot_packbits.bin")')!=1:
        raise ValueError("Missing or duplicated built-in raster source")
    (root/"src/ui/flux_boot_packbits.bin").write_bytes(packed)
    boot.write_text(s)
    print(f"Compressed built-in Flux raster: 1024 -> {len(packed)} bytes; verified exact")

if __name__=="__main__":
    if len(sys.argv)!=2:
        raise SystemExit("usage: apply-raster-packbits.py GENERATED_AURA")
    apply(Path(sys.argv[1]))
