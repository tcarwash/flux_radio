"""Byte/pixel equivalence for the opt-in shared K6 raster-page renderer."""
from pathlib import Path
import importlib.util
import random
ROOT=Path(__file__).resolve().parents[1]
PATCH=ROOT/'firmware/k6-aura/apply-raster-page-render-opt.py'

def old_pixels(page_data:bytes,page:int):
    # Original nested, byte-major/vertical-bit source traversal.
    return [(col,page*8+bit)
            for col,byte in enumerate(page_data)
            for bit in range(8)
            if byte & (1<<bit)]

def scan_pixels(page_data:bytes,page:int):
    # The exact Rust scan iterator order: 0..pixels.len()*8, x=i>>3, bit=i&7.
    result=[]
    for i in range(len(page_data)*8):
        x=i>>3
        bit=i&7
        if page_data[x] & (1<<bit):
            result.append((x,page*8+bit))
    return result

def test_exhaustive_single_byte_bitmap_values_and_all_pages():
    for page in range(8):
        for value in range(256):
            assert old_pixels(bytes([value]),page)==scan_pixels(bytes([value]),page)

def test_real_raster_and_randomized_full_page_maps():
    from_random=random.Random(23108)
    samples=[bytes(128),bytes([255])*128,
             bytes((i&255 for i in range(128))),
             bytes((255-i&255 for i in range(128)))]
    samples += [from_random.randbytes(128) for _ in range(48)]
    for page in range(8):
        for sample in samples:
            assert old_pixels(sample,page)==scan_pixels(sample,page)

def test_full_1k_page_major_splash():
    source=(ROOT/'flux-art-kit/flux-arrays/splash.bin').read_bytes()
    assert len(source)==1024
    orig=[xy for page in range(8) for xy in old_pixels(source[128*page:128*page+128],page)]
    new=[xy for page in range(8) for xy in scan_pixels(source[128*page:128*page+128],page)]
    assert orig==new

def test_opt_in_guard_and_both_replacements_only_generated_checkout():
    content=PATCH.read_text()
    assert 'root.name != "aura-fd6818b-port"' in content
    assert 'root.parent.name != "build"' in content
    assert "fn draw_bitmap_page<" in content
    assert "lcd.draw_iter((0..(pixels.len() * 8)).filter_map" in content
    assert "LOGO_ORIGINAL" in content and "STORED_ORIGINAL" in content
    builder=(ROOT/'firmware/k6-aura/build-fd6818b.sh').read_text()
    assert builder.count('apply-raster-page-render-opt.py')==2
    assert builder.count('K6_RASTER_PAGE_RENDER_OPT must be 0 or 1')==2
    assert builder.count('K6_RASTER_PAGE_RENDER_OPT:-0')==4  # two guard + two PackBits prerequisites
    assert "K6_RASTER_PAGE_RENDER_OPT must be 0 or 1" in builder
