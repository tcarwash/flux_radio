"""Linked UV-21 module API2: actual portrait screen + key API.

The test uses synthetic test-key signed modules in the pinned Unicorn
emulator, never a real radio, private signing key or flashing tool.
"""
import os
import subprocess
import sys
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import flux_uv21_reference as uv21


def test_module_api2_screen_from_portable_source_and_old_u2m_abi():
    source=os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("pinned UV-21 emulator checkout required")
    img=uv21.build(source)
    assert img["flash_bytes"] < 57000  # bounded read-only diagnostics and UART fallback
    assert img["ram_remaining_bytes"] >= 2048
    script=r"""
import pathlib,subprocess,sys,struct
from modem import uv21mod,picmod
from sim.uv21 import board
from test_uv21_mod import upload
from test_uv21_surf import until,wait
p=pathlib.Path(sys.argv[1])
syms={v[2]:int(v[0],16) for line in subprocess.check_output(
    ['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines()
    if len(v:=line.split())==3}
for name in ['flux_uv21_mod_ui_text','flux_uv21_mod_ui_bar',
             'flux_uv21_mod_ui_flush','flux_uv21_mod_key_poll','um_api',
             'mod_text','mod_bar_num']:
    assert name in syms,name
# Check the real host advertised ABI2, API2.  Older U2M1 module images
# still have the exact same shared prefix and remain acceptable.
fw=picmod.key_image(p.read_bytes(),board.KEY)
b=board.UV21Board(fw,syms,band=[
    board.Station('carrier',439515000,-65,width_hz=3000)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
abi,lvl=struct.unpack('<HH',b.mu.mem_read(syms['um_api'],4))
assert abi==2 and lvl>=2,(abi,lvl)
code=uv21mod.build(sys.argv[2],defines=['FLUX_MODULE_TARGET_UV21=1'])
ret,out=upload(b,board.signed(code))
assert ret>=1,(ret,out[-750:])
assert 'RXMAP hits=' in out,out[-750:]
import re
stk=re.search(r'um stk=([0-9a-f]{4})',out)
assert stk and int(stk.group(1),16)>=0x400,(stk,out[-750:])
view=b.mu.mem_read(syms['mod_text'],6*22)
assert view[:9]==b'RX SURVEY',view[:22]
assert view[22:22+4]==b'DONE',view[22:44]
assert b'RXMAP hits=' in view[3*22:4*22],view[3*22:4*22]
assert b.mu.mem_read(syms['mod_bar_num']+1,1)[0]==255
# The module page used the actual RGB565 driver; pixels are not
# synthesized by the browser's theme preview.
non_bg=sum(v not in (None,0x08c4) for row in b.lfb[:160] for v in row)
assert non_bg>75,non_bg
assert all(v==0x22 for r,v in b.tx_watch if r==0x36)
assert not b.pins.out(board.B,2)
# A second, distinct portable application uses the same host UI2.
b2=board.UV21Board(fw,syms,band=[
    board.Station('carrier',433500000,-70)],noise_db=0)
assert 'boot done' in b2.run(until='boot done',limit=300000000)
assert until(b2,'flux home',5)[0]
code=uv21mod.build(sys.argv[3],defines=['FLUX_MODULE_TARGET_UV21=1'])
ret,out=upload(b2,board.signed(code))
assert ret==0,(ret,out[-700:])
view=b2.mu.mem_read(syms['mod_text'],6*22)
assert view[:9]==b'RF LIMITS',view[:22]
assert view[22:22+4]==b'DONE',view[22:44]
assert all(v==0x22 for r,v in b2.tx_watch if r==0x36)
"""
    subprocess.run([sys.executable,"-c",script,img["image"],
                    str(ROOT/"modules/portable/rx_survey.c"),
                    str(ROOT/"modules/portable/rflimits.c")],
                   cwd=source,check=True,timeout=165)


def test_u2m_append_only_api_contract_preserves_level1_prefix():
    adapter=(ROOT/"c/common/flux_module_view.h").read_text()
    overlay=(ROOT/"radios/uv21-reference/lean-overlay.py").read_text()
    native=(ROOT/"radios/uv21-reference/flux_module_ui2.c").read_text()
    assert "um_api_t v1;" in adapter
    assert "api->level<2" in adapter
    assert "#define UM_LEVEL 3" in overlay
    assert "mod_api" in overlay and "front_end" in overlay
    assert "flux_uv21_mod_ui_reset();" in overlay
    assert "key_poll" in native and "keys_pop" in native
    assert "panel_fill" in native and "text_draw" in native
    assert "bk_write_reg" not in native and "tx_" not in native
    assert "nor_" not in native
