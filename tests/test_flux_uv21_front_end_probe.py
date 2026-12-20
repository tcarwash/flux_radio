"""The bench module must restore the RF path and remain receive-only."""
import os
import pathlib
import subprocess
import sys

import pytest

ROOT=pathlib.Path(__file__).resolve().parents[1]
SRC=ROOT/"radios/uv21-reference/bench_front_end_probe.c"
sys.path.insert(0,str(ROOT/"tools"))
import flux_uv21_reference as uv21


def test_rx_front_end_module_in_emulator():
    source=os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE to pinned upstream source")
    source=pathlib.Path(source).resolve()
    firmware=uv21.build(source)
    script=r"""
import pathlib,subprocess,sys,re
from modem import uv21mod, picmod
from sim.uv21.board import UV21Board,KEY,Station
from test_uv21_surf import until,wait
from test_uv21_mod import upload
image=pathlib.Path(sys.argv[1])
source=pathlib.Path(sys.argv[2])
nm=subprocess.check_output(['llvm-nm',str(image.with_suffix('.elf'))],text=True)
syms={x[2]:int(x[0],16) for line in nm.splitlines() if len(x:=line.split())==3}
patched=picmod.key_image(image.read_bytes(),KEY)
b=UV21Board(patched,syms,band=[Station("wx",162550000,-72)],
            noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
compiled=uv21mod.build(str(source))
signed=uv21mod.image(*compiled, serial=1, key=KEY)
ret,out=upload(b,signed)
rows=re.findall(r'fe mode=(\d) hz=(\d+) rssi=(-?[\d.]+)',out)
assert len(rows)==16, (len(rows),out[-900:])
assert 'fe start saved=1' in out and 'fe done restored=1 rows=16' in out
assert ret==16
wait(b,.7)  # SURF briefly checks its 440.850 MHz wake frequency on return.
assert b.tuned_hz()==439500000
code,entry=uv21mod.build(str(source.with_name("bench_rx_registers.c")))
ret2,out2=upload(b,uv21mod.image(code,entry,serial=2,key=KEY))
assert ret2==0, out2[-500:]
assert "rx regs rf=4829 pa=0022" in out2, out2[-500:]
assert "rx mode=1" in out2, out2[-500:]
assert all(v==0x22 for reg,v in b.tx_watch if reg==0x36)
"""
    env=os.environ.copy()
    env["PYTHONPATH"]=".:tests"
    subprocess.run([sys.executable,"-c",script,firmware["image"],str(SRC)],
                   cwd=source,env=env,check=True,timeout=90)
