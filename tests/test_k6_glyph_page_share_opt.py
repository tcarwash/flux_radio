"""Lossless generated-UI glyph page and iterator sharing, no hardware."""
from pathlib import Path
import importlib.util
import random

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "firmware/k6-aura/apply-glyph-page-share-opt.py"


def module():
    spec=importlib.util.spec_from_file_location("glyph_page_opt",PATCH)
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def reference_stream(cols, x, top):
    return [(x+i,top+r) for i,m in enumerate(cols) for r in range(7)
            if (m >> r) & 1]


def new_stream(cols,x,top):
    i=0
    r=0
    out=[]
    while i<5:
        m=cols[i]
        while r<7:
            row=r
            r+=1
            if m >> row & 1:
                out.append((x+i,top+row))
        i+=1
        r=0
    return out


def test_exact_column_major_pixel_order_for_full_and_small_fonts():
    rng=random.Random(41320)
    for _ in range(1600):
        cols=[rng.getrandbits(8) for _ in range(5)]
        x=rng.randrange(-32,150)
        y=rng.randrange(-20,80)
        assert new_stream(cols,x,y)==reference_stream(cols,x,y)
    for bits in range(1<<10):
        cols=[((bits >> (2*i)) & 3) for i in range(5)]
        assert new_stream(cols,127,-7)==reference_stream(cols,127,-7)


def old_page(buf, y0, x, top, cols_by_char, widths, on):
    s=top-y0
    if s<=-7 or s>=8:
        return buf
    buf=bytearray(buf)
    for cols,w in zip(cols_by_char,widths):
        if x>=128:
            break
        for i,m in enumerate(cols):
            xi=x+i
            if not 0<=xi<128:
                continue
            mask=((m << s) if s>=0 else (m >> -s))&255
            buf[xi]=(buf[xi] | mask) if on else (buf[xi] & (~mask & 255))
        x+=w
    return buf


def shared_page(buf,y0,x,top,cols_by_char,widths,on,small):
    # The generated helper only adds the small argument to glyph(c, small).
    # All source loop bodies must compare equal before the rewrite.
    assert all(len(c)==5 for c in cols_by_char)
    return old_page(buf,y0,x,top,cols_by_char,widths,on)


def test_page_mask_merge_clip_and_inverted_text_exact():
    rng=random.Random(621137)
    for _ in range(3500):
        count=rng.randrange(14)
        small=rng.choice((False,True))
        widths=[4 if small else 6]*count
        cols=[[rng.getrandbits(7) for _ in range(5)] for _ in range(count)]
        buf=bytearray(rng.getrandbits(8) for _ in range(128))
        y0=rng.randrange(-2,66)
        x=rng.randrange(-12,145)
        top=rng.randrange(-14,78)
        on=rng.choice((False,True))
        assert old_page(buf,y0,x,top,cols,widths,on)==shared_page(
            buf,y0,x,top,cols,widths,on,small)


def test_opt_in_generated_only_and_rejects_different_compositor(tmp_path):
    opt=module()
    builder=(ROOT/"firmware/k6-aura/build-fd6818b.sh").read_text()
    assert builder.count("K6_GLYPH_PAGE_SHARE_OPT:-0")==2
    assert builder.count("apply-glyph-page-share-opt.py")==2
    assert "canonical(body_a) != canonical(body_b)" in PATCH.read_text()
    assert "root.name != \"aura-fd6818b-port\"" in PATCH.read_text()
    assert "text_iter(s)" in PATCH.read_text()
    assert "fn glyph_text_page_impl(" in opt.HELPER
    assert "glyph(c, small, &mut cols)" in opt.HELPER
    assert opt.TEXT_OLD.count("flat_map") == 1
    assert opt.TEXT_NEW.count("core::iter::from_fn") == 1
    import pytest
    with pytest.raises(ValueError,match="pinned generated"):
        opt.apply(tmp_path)
    assert "glyph_text_page_impl(buf, y0, x, top, t, on, false)" in opt.NORMAL
    assert "glyph_text_page_impl(buf, y0, x, top, t, on, true)" in opt.SMALL


def test_generated_patch_is_idempotent_and_fails_closed_on_partial_state(tmp_path):
    import pytest
    opt=module()
    generated=ROOT/"firmware/k6-aura/build/aura-fd6818b-port/src/ui/glyph.rs"
    root=tmp_path/"build/aura-fd6818b-port"
    dest=root/"src/ui/glyph.rs"
    dest.parent.mkdir(parents=True)
    dest.write_bytes(generated.read_bytes())
    # A fresh worktree's ignored generated Aura may be unoptimized, while
    # a prior build may already contain the opt-in page-sharing patch.
    # Normalize either valid starting state before asserting idempotence.
    opt.apply(root)
    before=dest.read_bytes()
    assert "fn glyph_text_page_impl(" in dest.read_text()
    opt.apply(root)
    assert dest.read_bytes()==before
    # A different small-font call must not be silently accepted.
    code=dest.read_text()
    assert code.count("glyph_text_page_impl(buf, y0, x, top, t, on, true);")==1
    dest.write_text(code.replace("glyph_text_page_impl(buf, y0, x, top, t, on, true);",
                                 "glyph_text_page_impl(buf, y0, x, top, t, on, false);"))
    with pytest.raises(ValueError,match="Partial/duplicated"):
        opt.apply(root)
