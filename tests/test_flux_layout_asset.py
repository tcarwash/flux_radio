"""FPL1 data-only projection of actual K6 widget descriptors."""
import binascii
import ctypes as C
import json
import os
from pathlib import Path
import subprocess
import sys
import pytest
from flux_theme_design import build_design, DEFAULT_PALETTE
from flux_theme_uart import layout_asset, palette_asset
from k6_feature_packs import THEME_EDITOR_PRESETS, theme_widgets
from k6_theme_package import migrate

ROOT=Path(__file__).resolve().parents[1]


def source(preset="classic"):
    token=THEME_EDITOR_PRESETS[preset]
    if preset=="classic":
        token=migrate(token)
        w=bytearray(theme_widgets(token))
        for i in range(0,len(w),5):
            if w[i]==8:
                w[i+1]=70
                w[i+3]=1
            elif w[i]==13:
                w[i+1]=32
        token=token.rsplit("-w",1)[0]+"-w"+w.hex()
    return json.dumps(build_design(token,dict(DEFAULT_PALETTE,accent="#ff0000"))).encode()


def test_layout_projection_and_transactional_native_validation(tmp_path):
    asset=layout_asset(source())
    assert len(asset)==33 and asset[:4]==b"FPL1"
    assert asset[18:23]==bytes([0,82,44,1,2])
    assert asset[23:31]==bytes.fromhex("c0f0fcfefcf0c000")
    assert int.from_bytes(asset[-2:],"big")==binascii.crc_hqx(asset[:-2],0)
    libpath=tmp_path/"theme.so"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror","-shared","-fPIC",
                    str(ROOT/"c/common/flux_theme.c"),"-o",str(libpath)],check=True)
    lib=C.CDLL(str(libpath))
    class Layout(C.Structure):
        _fields_=[("flags",C.c_uint8),("x",C.c_uint8*2),("font",C.c_uint8*2),("marker",C.c_uint8*8)]
    class Design(C.Structure):
        _fields_=[("colors",C.c_uint16*7),("layout",Layout)]
    lib.flux_theme_design_decode.argtypes=[C.POINTER(Design),C.c_void_p,C.c_uint]
    lib.flux_theme_design_decode.restype=C.c_int
    out=Design()
    def decode(blob):return lib.flux_theme_design_decode(C.byref(out),C.create_string_buffer(blob),len(blob))
    assert decode(asset)==1
    assert list(out.layout.x)==[82,44] and list(out.layout.font)==[1,2]
    assert out.layout.flags==0 and any(out.layout.marker)
    assert lib.flux_theme_generation()==0
    before=bytes(out)
    bad=[]
    for i in range(len(asset)):
        b=bytearray(asset);b[i]^=1;bad.append(bytes(b))
    for i,v in [(18,4),(19,23),(20,57),(21,0),(22,3),(23,1)]:
        b=bytearray(asset[:-2]);b[i]=v
        bad.append(bytes(b)+binascii.crc_hqx(b,0).to_bytes(2,"big"))
    b=bytearray(asset[:-2]);b[23:31]=bytes(8)
    bad.append(bytes(b)+binascii.crc_hqx(b,0).to_bytes(2,"big"))
    for blob in bad+[asset[:-1],asset+b"x"]:
        assert decode(blob)==0
        assert bytes(out)==before
    assert decode(palette_asset(source()))==1
    assert out.layout.flags==3 and list(out.layout.x)==[56,56]
    assert list(out.layout.font)==[2,2] and not any(out.layout.marker)


def test_linked_layout_preview_apply_and_legacy_restore(tmp_path):
    import flux_uv21_reference as uv
    ref=os.environ.get("FLUX_UV21_REFERENCE")
    if not ref:pytest.skip("pinned ARM emulator required")
    r=uv.build(ref)
    assert r["flash_bytes"]<57000 and r["ram_remaining_bytes"]>=3200
    script=r"""
import sys,subprocess
from pathlib import Path
from sim.uv21 import board
from test_uv21_surf import until,wait,tap
from flux_uv21_library import build_bank
p=Path(sys.argv[1])
syms={v[2]:int(v[0],16) for line in subprocess.check_output(
 ['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines() if len(v:=line.split())==3}
asset=bytes.fromhex(sys.argv[2]);legacy=bytes.fromhex(sys.argv[3])
bad=bytearray(asset);bad[-1]^=1
bank,_=build_bank({0:bytes(bad),7:asset,8:legacy})
b=board.UV21Board(p.read_bytes(),syms)
b.nor_mem[0x160000:0x1e0000]=bank
old=bytes(b.nor_mem)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
wait(b,.5);initial=b.tuned_hz()
assert b.lfb[20][0]==0x4e7b
def key(k):
    return tap(b,k,.4)
def designer():
    key('MENU')
    for _ in range(7):key('DOWN')
    log=key('MENU')
    if 'flux palette valid=1 id=7' not in log:assert until(b,'flux palette valid=1 id=7',5)[0]
    wait(b,.3)
designer()
assert b.lfb[20][110]==0xf800 # sample header
assert b.lfb[32][17]==0xf800 # custom focus sprite
assert b.lfb[30][4]!=0xf800 # no top border or rail
assert b.tuned_hz()==initial
# Cancel; old standby layout remains.
key('EXIT');key('EXIT')
assert b.lfb[20][0]==0x4e7b
# Re-enter: selection stays on Designer.
key('MENU')
log=key('MENU')
if 'flux palette valid=1 id=7' not in log:assert until(b,'flux palette valid=1 id=7',5)[0]
key('MENU');wait(b,.3)
bg=int.from_bytes(asset[4:6],'big');fg=int.from_bytes(asset[6:8],'big')
assert b.lfb[20][0]==bg
assert b.lfb[22][17]==0xf800
assert all(px==bg for row in b.lfb[22:42] for px in row[24:82])
assert any(px==fg for row in b.lfb[27:37] for px in row[82:124])
assert b.tuned_hz()==initial
key('AB');wait(b,.3)
assert b.lfb[82][17]==0xf800 and b.lfb[22][17]==bg
assert any(px==fg for row in b.lfb[82:102] for px in row[44:114])
assert b.tuned_hz()==146520000
# Legacy palette remains available and restores default widget geometry.
key('MENU');log=key('MENU')
if 'flux palette valid=1 id=7' not in log:assert until(b,'flux palette valid=1 id=7',5)[0]
key('DOWN');key('MENU');wait(b,.4)
assert b.lfb[80][0]==0xf800 and b.lfb[82][17]==bg
assert b.tuned_hz()==146520000
assert bytes(b.nor_mem)==old and all(op==3 for op,addr in b.nor_ops)
assert all(v==0x22 for r,v in b.tx_watch if r==0x36)
print('FPL1 preview, cancel, both widget anchors and legacy restore passed')
"""
    subprocess.run([sys.executable,"-c",script,r["image"],layout_asset(source()).hex(),
                    palette_asset(source()).hex()],cwd=ref,check=True,timeout=110)
