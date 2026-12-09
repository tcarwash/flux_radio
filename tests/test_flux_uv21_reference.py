"""Optional real-image emulation against the pinned upstream checkout."""
import os
from pathlib import Path
import subprocess
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import flux_uv21_reference as uv21


def test_lean_reference_boot_and_modules():
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE to the pinned upstream checkout")
    result = uv21.build(source)
    assert not result["sotto_enabled"] and not result["flash_allowed"]
    assert result["flash_bytes"] < 30000
    script = r"""
import pathlib,subprocess,sys
from sim.uv21 import board
from modem import picmod
p=pathlib.Path(sys.argv[1])
image=p.read_bytes()
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={l.split()[2]:int(l.split()[0],16) for l in nm.splitlines() if len(l.split())==3}
assert not any(n.startswith(('uv21_sotto','sp_init','sp_play','sp_packet')) for n in syms)
from test_uv21_mod import radio,send,upload,MOD,signed,uv21mod
b=radio((picmod.key_image(image,board.KEY),syms))
got,_=send(b,'um s 1A46B680 0001')
assert got.startswith('um bad sotto-disabled')
got,_=send(b,'um ?',r'um abi=\S+ room=\S+')
assert got=='um abi=2 room=3000'
ret,_=upload(b,signed(uv21mod.build(str(pathlib.Path(MOD)/'hello.c'))))
assert ret==0x4829
assert all(not(v&0x00f0 and v&0x000e) for r,v in b.tx_watch if r==0x30)
"""
    subprocess.run([sys.executable,"-c",script,result["image"]],cwd=source,check=True,timeout=90)
