"""Generated full-glyph compact text iterator preserves pixel order and output."""
from pathlib import Path
import random

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/"firmware/k6-aura/apply-compact-text-draw-opt.py"

def old_pixels(mask, w, h, gx, gy, px, baseline):
    # Original row-major nested loops with one draw_iter per ink pixel.
    return [(px+x,baseline+y) for y in range(h) for x in range(w)
            if mask[y*w+x]]

def new_pixels(mask,w,h,gx,gy,px,baseline):
    # State machine from Rust core::iter::from_fn glyph-stream body.
    x=0;y=0;result=[]
    while y<h:
        bx=x;by=y
        x+=1
        if x==w:x=0;y+=1
        if mask[by*w+bx]:
            result.append((px+bx,baseline+by))
    return result

def test_all_small_bitmaps_and_geometry():
    for w,h in ((1,1),(2,1),(2,2),(3,2),(4,2)):
        for bits in range(1<<(w*h)):
            mask=[bool(bits & (1<<i)) for i in range(w*h)]
            assert old_pixels(mask,w,h,0,0,12,7)==new_pixels(mask,w,h,0,0,12,7)

def test_randomized_font_glyphs_and_display_offsets():
    r=random.Random(17304)
    for w,h in ((4,6),(5,8),(6,10),(10,17)):
        for _ in range(250):
            mask=[r.randrange(3)==0 for _ in range(w*h)]
            bx=r.randint(-90,127);by=r.randint(-18,64)
            assert old_pixels(mask,w,h,0,0,bx,by)==new_pixels(mask,w,h,0,0,bx,by)

def test_builder_opt_in_generated_checkout_and_unique_replacement():
    s=SRC.read_text()
    assert 'root.name!="aura-fd6818b-port"' in s
    assert 'root.parent.name!="build"' in s
    assert "code.count(ORIGINAL)!=1" in s
    assert "core::iter::from_fn" in s
    assert "if x==w as i32 { x=0; y+=1; }" in s
    builder=(ROOT/'firmware/k6-aura/build-fd6818b.sh').read_text()
    assert builder.count('apply-compact-text-draw-opt.py')==2
    assert builder.count('K6_TEXT_DRAW_ITER_OPT:-0')==2
