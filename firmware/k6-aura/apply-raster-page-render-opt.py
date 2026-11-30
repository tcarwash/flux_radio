#!/usr/bin/env python3
"""Opt-in common 128-column bitmap renderer for generated K6 boot UI.

Reuses the exact page-major bit order for the built-in raster and SPI-stored
user boot logo. No user asset, LCD geometry, SPI permissions or settings change.
"""
from pathlib import Path
import sys

HELPER = '''
// Share the exact 128-column page-major bitmap interpretation between the
// built-in raster and installed user boot logo. No 1 KiB scratch or heap.
#[inline(never)]
fn draw_bitmap_page<D: DrawTarget<Color = BinaryColor>>(
    lcd: &mut D, pixels: &[u8], page: usize,
) {
    lcd.draw_iter((0..(pixels.len() * 8)).filter_map(|i| {
        let x = i >> 3;
        let bit = i & 7;
        if pixels[x] & (1u8 << bit) != 0 {
            Some(Pixel(Point::new(x as i32, (page * 8 + bit) as i32), BinaryColor::On))
        } else {
            None
        }
    })).ok();
}
'''
LOGO_ORIGINAL = '''        let row = &page_buf[page * 128..page * 128 + 128];
        let pixels = row.iter().enumerate().flat_map(move |(col, &byte)| {
            (0..8usize)
                .filter(move |bit| byte & (1 << bit) != 0)
                .map(move |bit| {
                    Pixel(
                        Point::new(col as i32, (page * 8 + bit) as i32),
                        BinaryColor::On,
                    )
                })
        });
        lcd.draw_iter(pixels).ok();'''
LOGO_SHARED = '''        draw_bitmap_page(lcd, &page_buf[page * 128..page * 128 + 128], page);'''
STORED_ORIGINAL = '''lcd.draw_iter(page.iter().enumerate().flat_map(|(x,&b)| (0..8).filter(move |&bit|b&(1<<bit)!=0).map(move |bit|Pixel(Point::new(x as i32,(i*8+bit) as i32),BinaryColor::On)))).ok();'''
STORED_SHARED = '''draw_bitmap_page(lcd, &page, i as usize);'''

def apply(root:Path) -> None:
    if root.name != "aura-fd6818b-port" or root.parent.name != "build":
        raise ValueError("Only the generated pinned Aura checkout can be patched")
    src=root/"src/ui/boot.rs"
    s=src.read_text()
    if "fn draw_bitmap_page<" not in s:
        anchor="/// Boot display mode 3: stored logo bitmap.\n"
        if s.count(anchor)!=1:
            raise ValueError("Missing unique boot logo insertion anchor")
        s=s.replace(anchor,HELPER+"\n"+anchor,1)
    elif s.count("fn draw_bitmap_page<")!=1:
        raise ValueError("Duplicate shared bitmap renderer")
    for original,new in ((LOGO_ORIGINAL,LOGO_SHARED),
                         (STORED_ORIGINAL,STORED_SHARED)):
        if s.count(original)==1:
            s=s.replace(original,new,1)
        elif s.count(new)!=1:
            raise ValueError("Missing/duplicated boot bitmap renderer")
    src.write_text(s)
    print("Installed common bitmap page renderer for both boot logo sources")

if __name__=="__main__":
    if len(sys.argv)!=2:
        raise SystemExit("usage: apply-raster-page-render-opt.py GENERATED_AURA")
    apply(Path(sys.argv[1]))
