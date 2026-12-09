#!/usr/bin/env python3
"""Opt-in: share exactly equivalent compact LCD page text compositors.

The 5x7 stock-font page renderer and 4x6 fallback page renderer have identical
clipping, column writes, and OR/AND semantics; only the glyph small flag differs.
This modifies only the pinned, generated Aura source, not user storage or ABI.
"""
from pathlib import Path
import re
import sys

HELPER = """// Identical per-page pixel compositor for stock 5x7 and 4x6.
#[inline(never)]
fn glyph_text_page_impl(
    buf: &mut [u8; 128], y0: i32, x: i32, top: i32,
    t: &[u8], on: bool, small: bool,
) {
    let s = top - y0;
    if s <= -7 || s >= 8 { return; }
    let mut x = x;
    for &c in t {
        if x >= 128 { break; }
        let mut cols = [0u8; 5];
        let w = glyph(c, small, &mut cols);
        for (i, &m) in cols.iter().enumerate() {
            let xi = x + i as i32;
            if !(0..128).contains(&xi) { continue; }
            let m = if s >= 0 { (m as u16) << s } else { (m as u16) >> -s } as u8;
            let p = &mut buf[xi as usize];
            *p = if on { *p | m } else { *p & !m };
        }
        x += w;
    }
}
"""
NORMAL = """pub fn text_page(buf: &mut [u8; 128], y0: i32, x: i32, top: i32, t: &[u8], on: bool) {
    glyph_text_page_impl(buf, y0, x, top, t, on, false);
}"""
SMALL = """pub fn text_small_page(buf: &mut [u8; 128], y0: i32, x: i32, top: i32, t: &[u8], on: bool) {
    glyph_text_page_impl(buf, y0, x, top, t, on, true);
}"""

TEXT_OLD = """        let x0 = x;
        let px = cols.into_iter().enumerate().flat_map(move |(i, m)| {
            (0..7).filter(move |&r| m >> r & 1 != 0).map(move |r| Pixel(Point::new(x0 + i as i32, top + r), ink))
        });
        lcd.draw_iter(px).ok();"""
TEXT_NEW = """        // One column-major glyph stream; same pixels and LCD order.
        let x0 = x;
        let mut i = 0usize;
        let mut r = 0i32;
        lcd.draw_iter(core::iter::from_fn(move || {
            while i < 5 {
                let m = cols[i];
                while r < 7 {
                    let row = r;
                    r += 1;
                    if m >> row & 1 != 0 {
                        return Some(Pixel(Point::new(x0 + i as i32, top + row), ink));
                    }
                }
                i += 1;
                r = 0;
            }
            None
        })).ok();"""

def text_iter(s: str) -> str:
    if s.count(TEXT_OLD) == 1:
        return s.replace(TEXT_OLD, TEXT_NEW, 1)
    if s.count(TEXT_NEW) == 1:
        return s
    raise ValueError('Unexpected stock-font text glyph iterator')

def extract(s: str, name: str):
    start = s.index(f"pub fn {name}(")
    opening = s.index("{", start)
    depth = 0
    for i in range(opening, len(s)):
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                return start, i + 1, s[opening + 1 : i]
    raise ValueError(f"unclosed {name}")

def apply(root: Path):
    if root.name != "aura-fd6818b-port" or root.parent.name != "build":
        raise ValueError("Only the pinned generated Aura may be patched")
    p = root / "src/ui/glyph.rs"
    s = p.read_text()
    if s.count("fn glyph_text_page_impl(") == 1:
        if s.count("glyph_text_page_impl(buf, y0, x, top, t, on, false);") != 1 or (
            s.count("glyph_text_page_impl(buf, y0, x, top, t, on, true);") != 1
        ):
            raise ValueError("Partial/duplicated page sharing")
        p.write_text(text_iter(s))
        return
    if s.count("pub fn text_page(") != 1 or s.count("pub fn text_small_page(") != 1:
        raise ValueError("Original per-page text functions missing/duplicated")
    a,b,body_a = extract(s, "text_page")
    c,d,body_b = extract(s, "text_small_page")
    def canonical(body):
        return re.sub(r"\s+", "", body).replace("glyph(c,true,", "glyph(c,false,")
    if canonical(body_a) != canonical(body_b):
        raise ValueError("Page composers are not pixel-equivalent; refusing rewrite")
    if not (a < b < c < d):
        raise ValueError("Unexpected page-composer order")
    s = s[:c] + SMALL + s[d:]
    s = s[:a] + HELPER + "\n" + NORMAL + s[b:]
    p.write_text(text_iter(s))
    print("Shared stock/4x6 LCD page compositor and streamlined stock-font draw iterator")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply-glyph-page-share-opt.py GENERATED_AURA")
    apply(Path(sys.argv[1]))
