"""Offline interoperability between Designer source and native palette decoder."""
import binascii
import ctypes as C
import json
from pathlib import Path
import subprocess
import pytest
from flux_theme_design import build_design, DEFAULT_PALETTE
from flux_theme_uart import palette_asset, command_from_design, rgb565
from k6_feature_packs import THEME_EDITOR_PRESETS

ROOT=Path(__file__).resolve().parents[1]

def design(palette=DEFAULT_PALETTE):
    return json.dumps(build_design(THEME_EDITOR_PRESETS["flux"],palette)).encode()

def test_projection():
    raw=design()
    blob=palette_asset(raw)
    assert len(blob)==20 and blob[:4]==b"FPA1"
    assert blob[4:18].hex()==command_from_design(raw).split()[2]
    assert int.from_bytes(blob[18:],"big")==binascii.crc_hqx(blob[:18],0)
    with pytest.raises(ValueError):
        palette_asset(design(dict(DEFAULT_PALETTE,foreground=DEFAULT_PALETTE["background"])))

def test_native_decode(tmp_path):
    path=tmp_path/"theme.so"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror","-shared","-fPIC",
        str(ROOT/"c/common/flux_theme.c"),"-o",str(path)],check=True)
    lib=C.CDLL(str(path))
    lib.flux_theme_palette_decode.argtypes=[C.POINTER(C.c_uint16),C.c_void_p,C.c_uint]
    lib.flux_theme_palette_decode.restype=C.c_int
    lib.flux_theme_generation.restype=C.c_uint32
    blob=palette_asset(design())
    out=(C.c_uint16*7)(*([0x1234]*7))
    generation=lib.flux_theme_generation()
    def decode(b):
        return lib.flux_theme_palette_decode(out,C.create_string_buffer(b),len(b))
    assert decode(blob)==1
    assert list(out)==[rgb565(v) for v in DEFAULT_PALETTE.values()]
    expected=list(out)
    merged=bytearray(blob[:18]);merged[6:8]=merged[4:6]
    malformed=[blob[:-1],blob+b"x",bytes(merged)+binascii.crc_hqx(merged,0).to_bytes(2,"big")]
    for i in range(len(blob)):
        changed=bytearray(blob);changed[i]^=1
        malformed.append(bytes(changed))
    for b in malformed:
        assert decode(b)==0
        assert list(out)==expected
    assert lib.flux_theme_generation()==generation
    assert not lib.flux_theme_custom_active()
    assert lib.flux_theme_custom_set(out)==1
    assert lib.flux_theme_custom_active()

def test_compiled_palette_browser():
    import os,sys
    import flux_uv21_reference as uv
    source=os.environ.get("FLUX_UV21_REFERENCE")
    if not source:pytest.skip("set FLUX_UV21_REFERENCE to pinned upstream")
    r=uv.build(source)
    assert r["flash_bytes"]<57000 and r["ram_remaining_bytes"]>=3200
    script=r"""
import sys,subprocess
from pathlib import Path
from sim.uv21 import board
from test_uv21_surf import until,wait,tap
sys.path.insert(0,sys.argv[2])
from flux_uv21_library import build_bank
from flux_theme_uart import palette_asset
from flux_theme_design import build_design,DEFAULT_PALETTE
from k6_feature_packs import THEME_EDITOR_PRESETS
import json
def asset(p):return palette_asset(json.dumps(build_design(THEME_EDITOR_PRESETS['flux'],p)).encode())
a=asset(dict(DEFAULT_PALETTE,accent='#ff0000'))
z=asset(dict(DEFAULT_PALETTE,accent='#00ff00'))
bad=bytearray(a);bad[-1]^=1
bank,_=build_bank({0:bytes(bad),7:a,11:b'opaque',254:z})
p=Path(sys.argv[1])
syms={v[2]:int(v[0],16) for line in subprocess.check_output(
    ['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines() if len(v:=line.split())==3}
b=board.UV21Board(p.read_bytes(),syms)
b.nor_mem[0x160000:0x1e0000]=bank
old=bytes(b.nor_mem)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
wait(b,.4)
b.tap('MENU',.15);assert until(b,'flux launcher',4)[0]
wait(b,.3)
for _ in range(7):tap(b,'DOWN',.25)
b.tap('MENU',.15)
assert until(b,r'flux palette valid=1 id=7',5)[0]
wait(b,.4)
assert b.lfb[83][110]==0xf800,hex(b.lfb[83][110])
assert b.lfb[20][110]==0xf800 # composed preview accent
assert b.lfb[0][0]==0x24af # actual theme not applied yet
for key,id in [('UP',254),('DOWN',7),('DOWN',254)]:
    b.tap(key,.15);assert until(b,rf'flux palette selected id={id}',5)[0]
    wait(b,.4)
assert b.lfb[83][110]==0x07e0,hex(b.lfb[83][110])
assert b.lfb[20][110]==0x07e0
b.tap('MENU',.15);assert until(b,'flux palette applied',5)[0]
wait(b,.4)
assert bytes(b.nor_mem)==old
assert all(op==3 for op,addr in b.nor_ops)
print('corrupt asset skipped, palette wrap, swatch colors and RAM apply passed')
"""
    subprocess.run([sys.executable,"-c",script,r["image"],str(ROOT/"tools")],cwd=source,check=True,timeout=90)
