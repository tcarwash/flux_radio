#!/usr/bin/env python3
"""Opt-in glyph-level draw iterator in the generated compact Aura font UI.

Preserves font atlas/glyph indices, coordinates, draw order, RGB monochrome
color, per-pixel errors, text spacing, newline and carriage-return semantics.
"""
from pathlib import Path
import sys

ORIGINAL = '''            for y in 0..h as i32 {
                for x in 0..w as i32 {
                    if f.image.pixel(Point::new(gx+x,gy+y))==Some(BinaryColor::On) {
                        lcd.draw_iter(core::iter::once(Pixel(Point::new(p.x+x,top+y),ink)))?;
                    }
                }
            }'''
SHARED = '''            // One row-major glyph stream (same glyph pixels and order).
            let mut x=0i32;
            let mut y=0i32;
            lcd.draw_iter(core::iter::from_fn(|| {
                while y < h as i32 {
                    let px=x;
                    let py=y;
                    x+=1;
                    if x==w as i32 { x=0; y+=1; }
                    if f.image.pixel(Point::new(gx+px,gy+py))==Some(BinaryColor::On) {
                        return Some(Pixel(Point::new(p.x+px,top+py),ink));
                    }
                }
                None
            }))?;'''

def apply(root:Path) -> None:
    if root.name!="aura-fd6818b-port" or root.parent.name!="build":
        raise ValueError("Only the generated Aura checkout can be patched")
    path=root/"src/ui/compact_text.rs"
    code=path.read_text()
    if code.count(ORIGINAL)!=1:
        raise ValueError(f"Missing/duplicated original font draw loop: {code.count(ORIGINAL)}")
    path.write_text(code.replace(ORIGINAL,SHARED,1))
    print("Installed glyph-level draw iterator in generated compact renderer")

if __name__=="__main__":
    if len(sys.argv)!=2:
        raise SystemExit("usage: apply-compact-text-draw-opt.py GENERATED_AURA")
    apply(Path(sys.argv[1]))
