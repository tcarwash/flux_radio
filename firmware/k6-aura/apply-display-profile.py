#!/usr/bin/env python3
"""Keep the generated Rust host's legacy screen geometry aligned with the C ABI.

Use compile-time literals so the K6 does not pay for an additional runtime
renderer, allocation, or dispatch table. Run after all other UI overlays.
"""
import argparse
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
HEADER = HERE.parents[1] / "c/k6/k6_mod.h"
DEFAULT_SRC = HERE / "build/aura-fd6818b-port/src"

def geometry(header=HEADER):
    names = ("KM_LCD_WIDTH", "KM_LCD_HEIGHT", "KM_LCD_COLS", "KM_LCD_LINES",
             "KM_LCD_CELL_W", "KM_LCD_CELL_H", "KM_WF_TOP", "KM_WF_ROWS")
    text = header.read_text()
    out = {}
    for name in names:
        values = re.findall(r"^#define\s+" + name + r"\s+(\d+)\b", text, re.M)
        if len(values) != 1:
            raise ValueError(f"expected one numeric ABI constant {name}")
        out[name] = int(values[0])
    # This adapter is specifically for the established SC5260 page layout.
    # Refuse an ABI geometry change rather than silently modifying legacy pixels.
    if tuple(out.values()) != (128, 64, 21, 6, 6, 10, 21, 30):
        raise ValueError("legacy K6 geometry changed; requires explicit ABI review")
    return out

def apply(src, header=HEADER):
    g = geometry(header)
    app = src / "app/pager.rs"
    ui = src / "ui/pager.rs"
    a, u = app.read_text(), ui.read_text()
    # Existing constants preserve their names and types for all call sites.
    for name, ty, key in (("MOD_LINES","usize","KM_LCD_LINES"),
                          ("MOD_COLS","usize","KM_LCD_COLS"),
                          ("WF_TOP","i32","KM_WF_TOP"),
                          ("WF_ROWS","i32","KM_WF_ROWS")):
        old = f"pub const {name}: {ty} = {g[key]};"
        new = old + f" // Flux display ABI: {key}"
        if new not in a:
            if a.count(old) != 1:
                raise ValueError(f"missing {name} declaration")
            a = a.replace(old, new, 1)
    anchor = "pub const MOD_COLS: usize = 21; // Flux display ABI: KM_LCD_COLS"
    consts = "\n".join(f"pub const {name}: i32 = {g[key]};" for name,key in (
        ("MOD_SCREEN_WIDTH","KM_LCD_WIDTH"),("MOD_SCREEN_HEIGHT","KM_LCD_HEIGHT"),
        ("MOD_CELL_WIDTH","KM_LCD_CELL_W"),("MOD_CELL_HEIGHT","KM_LCD_CELL_H")))
    if consts not in a:
        if a.count(anchor) != 1:
            raise ValueError("missing geometry insertion anchor")
        a = a.replace(anchor, anchor + "\n" + consts, 1)
    # Only the legacy module rendering functions; do not alter unrelated
    # native UI or the Explore page implementation.
    start = u.index("pub fn draw_mod_screen")
    end = u.index("pub fn draw_mod_page",start)
    # Limit the page body to its next top-level closing brace.
    end = u.index("\n}",end) + 2
    body = u[start:end]
    old = "use app::pager::{MOD_COLS, MOD_GLYPH_COLS, MOD_LINES, WF_TOP};"
    new = "use app::pager::{MOD_COLS, MOD_GLYPH_COLS, MOD_LINES, WF_TOP, MOD_CELL_WIDTH, MOD_CELL_HEIGHT, MOD_SCREEN_WIDTH};"
    if old in body:
        if body.count(old) != 2:
            raise ValueError("expected both module renderers")
        body = body.replace(old,new)
    elif body.count(new) != 2:
        raise ValueError("missing module renderer imports")
    for old,new,count in (
        ("9 + 10 * i as i32","MOD_CELL_HEIGHT - 1 + MOD_CELL_HEIGHT * i as i32",2),
        ("6 * n as i32","MOD_CELL_WIDTH * n as i32",2),
        ("6 * k as i32","MOD_CELL_WIDTH * k as i32",1),
        ("(x + w).min(128)","(x + w).min(MOD_SCREEN_WIDTH)",1),
        ("rect(buf, 0, 0, 128, 11, true)","rect(buf, 0, 0, MOD_SCREEN_WIDTH, MOD_CELL_HEIGHT + 1, true)",1),
        ("Size::new(128, 64)), BinaryColor::Off)","Size::new(MOD_SCREEN_WIDTH as u32, app::pager::MOD_SCREEN_HEIGHT as u32)), BinaryColor::Off)",1),
        ("Size::new(128, 11)), BinaryColor::On)","Size::new(MOD_SCREEN_WIDTH as u32, (MOD_CELL_HEIGHT + 1) as u32)), BinaryColor::On)",1),
    ):
        if old in body:
            if body.count(old) != count:
                raise ValueError(f"expected {count} renderer anchors: {old}")
            body = body.replace(old,new)
        elif body.count(new) != count:
            raise ValueError(f"missing renderer anchor: {old}")
    u = u[:start] + body + u[end:]
    # Validate every anchor before updating either generated file.
    app.write_text(a)
    ui.write_text(u)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src",type=Path,default=DEFAULT_SRC)
    apply(parser.parse_args().src)
