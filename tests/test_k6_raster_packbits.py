"""Lossless bounded raster compressor and 128-byte streaming boot decoder tests."""
from pathlib import Path
import importlib.util
import random
import pytest

ROOT = Path(__file__).resolve().parents[1]
FILE=ROOT/'firmware/k6-aura/apply-raster-packbits.py'
spec=importlib.util.spec_from_file_location('k6_raster_packbits',FILE)
pack=importlib.util.module_from_spec(spec)
spec.loader.exec_module(pack)

def rust_page_stream(compressed:bytes):
    # Mirrors generated Rust decoder: run, is_repeat, repeated, src persist
    # across the eight 128-byte LCD pages.
    src=0;run=0;is_repeat=False;repeated=0
    pages=[]
    for pg in range(8):
        row=bytearray(128)
        for i in range(128):
            if run==0:
                token=compressed[src];src+=1
                run=(token&127)+1
                is_repeat=bool(token&128)
                if is_repeat:
                    repeated=compressed[src];src+=1
            if is_repeat:
                row[i]=repeated
            else:
                row[i]=compressed[src];src+=1
            run-=1
        pages.append(bytes(row))
    assert run==0 and src==len(compressed)
    return b''.join(pages)

def test_real_flux_splash_full_byte_for_byte_and_pixel_parity():
    data=(ROOT/'flux-art-kit/flux-arrays/splash.bin').read_bytes()
    assert len(data)==1024
    encoded=pack.encode(data)
    assert len(encoded)==340
    assert pack.decode(encoded)==data
    assert rust_page_stream(encoded)==data
    # Preserve LCD on-pixel locations in its native page-major order.
    actual=[(x,page*8+bit)
            for page in range(8)
            for x,v in enumerate(rust_page_stream(encoded)[128*page:128*page+128])
            for bit in range(8) if v&(1<<bit)]
    expected=[(x,page*8+bit)
              for page in range(8)
              for x,v in enumerate(data[128*page:128*page+128])
              for bit in range(8) if v&(1<<bit)]
    assert actual==expected

def test_compression_stays_lossless_across_all_run_boundaries():
    rnd=random.Random(37119)
    samples=[bytes(1024),bytes([255])*1024,
             bytes([0,255])*512,bytes(range(256))*4,
             bytes([37])*127+bytes([0])*129+bytes([37])*768,
             bytes([1])*128+bytes([2])*127+bytes([3])*129+bytes(640)]
    for _ in range(80):
        samples.append(rnd.randbytes(1024))
    for sample in samples:
        encoded=pack.encode(sample)
        assert pack.decode(encoded)==sample
        assert rust_page_stream(encoded)==sample

def test_builder_patches_every_regeneration_and_is_opt_in():
    builder=(ROOT/'firmware/k6-aura/build-fd6818b.sh').read_text()
    assert builder.count('apply-raster-packbits.py')==2
    assert builder.count('K6_RASTER_PACKBITS:-0')==2
    source=FILE.read_text()
    assert "root.name!=\"aura-fd6818b-port\"" in source
    assert "root.parent.name!=\"build\"" in source
    assert 'if decode(packed)!=raw' in source
    assert 'len(raw)!=1024' in source
    assert 'let mut row = [0u8; 128];' in source
    assert 'draw_bitmap_page(lcd, &row, pg)' in source

def test_refuses_untrusted_checkout_and_missing_shared_renderer(tmp_path):
    with pytest.raises(ValueError,match='pinned generated'):
        pack.apply(tmp_path)
    root=tmp_path/'build'/'aura-fd6818b-port'
    (root/'src/ui').mkdir(parents=True)
    (root/'src/ui/flux_boot.bin').write_bytes(bytes(1024))
    (root/'src/ui/boot.rs').write_text('pub fn draw_raster() {\n'+pack.ORIGINAL+'\n}')
    with pytest.raises(ValueError,match='bitmap-page renderer'):
        pack.apply(root)
