"""Real ARM live serial return, arena ownership and audio regression."""
import os
from pathlib import Path
import subprocess
import sys
import pytest
import flux_uv21_reference as uv

ROOT=Path(__file__).resolve().parents[1]

def test_live_ram_return_and_catalog_rebuild():
    source=os.environ.get("FLUX_UV21_REFERENCE")
    if not source:pytest.skip("pinned UV21 emulator required")
    r=uv.build(source)
    assert r["flash_bytes"]<57000
    script=r"""
import sys,subprocess,hashlib,re
from pathlib import Path
from sim.uv21 import board
from modem import picmod
from test_uv21_surf import until,wait,tap
import flux_live_serial as live
from modem import uv21mod
from flux_uv21_library import build_bank,envelope,named_code
from flux_theme_uart import command_from_palette
from flux_theme_design import DEFAULT_PALETTE
p=Path(sys.argv[1])
syms={v[2]:int(v[0],16) for ln in subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines() if len(v:=ln.split())==3}
b=board.UV21Board(picmod.key_image(p.read_bytes(),board.KEY),syms)
code,entry=uv21mod.build(sys.argv[2],defines=['FLUX_MODULE_TARGET_UV21=1'])
named,ne=named_code(code,entry,'RX STATUS')
bank,_=build_bank({4:envelope(named,ne,1,board.KEY,4,level=1),7:envelope(named,ne,2,board.KEY,7,level=1)})
b.nor_mem[0x160000:0x1e0000]=bank
old=bytes(b.nor_mem)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
wait(b,.5)
class EmulatedCable:
    def __init__(self):self.rx=b''
    @property
    def in_waiting(self):return len(self.rx)
    def write(self,data):b.serial_in(data)
    def flush(self):pass
    def read(self,n):
        if not self.rx:self.rx=b.step(100000).encode()
        x,self.rx=self.rx[:n],self.rx[n:]
        return x
link=live.UV21Link(EmulatedCable(),timeout=15)
hz=b.tuned_hz()
serial=100
def run(screen,audio):
    global serial
    serial+=1
    print('before',screen,link.status(),flush=True)
    result=link.run(live.signed_ram_image(code,entry,serial,board.KEY),timeout=20)
    assert result['return_value']==0x4829
    assert any('Flux RX ' in ln and 'chip 4829' in ln for ln in result['lines'])
    pat=rf'flux live resumed screen={screen} hz={hz:08x} audio={audio}'
    end=__import__('time').monotonic()+15
    while True:
        line=link.read_line(end)
        if re.fullmatch(pat,line):break
    wait(b,.4)
    assert b.tuned_hz()==hz,(screen,b.tuned_hz(),hz)
    assert b.pins.out(board.B,2)==(audio==1)
    status=link.status()
    print('after',screen,status,result,flush=True)
    assert status['stack_spare_bytes']>=2048,status
    return status
run(0,0)
# Launcher keeps selected row and monitor ownership.
tap(b,'MENU',.3)
for _ in range(7):tap(b,'UP',.24)
tap(b,'MENU',.3);wait(b,.2)
assert b.pins.out(board.B,2)==1
run(13,1)
# Select Catalog (index 3) by moving down ten from RX AUDIO index 9.
for _ in range(10):tap(b,'DOWN',.22)
log=tap(b,'MENU',.3)
if 'flux catalog valid=1 count=2' not in log:assert until(b,'flux catalog valid=1 count=2',5)[0],log
tap(b,'DOWN',.3)
run(4,1)
# A read-only library list also clobbers the arena; restore catalog again.
link.send("fs list")
end=__import__("time").monotonic()+15
lines=[]
while True:
    line=link.read_line(end);lines.append(line)
    if line.startswith("flux live resumed "):break
assert "fs list count=2" in lines,lines
assert lines[-1]==f"flux live resumed screen=4 hz={hz:08x} audio=1"
# Keypad run uses same old catalog path: selection must remain second entry.
log=tap(b,'MENU',.4)
if 'fs run id=07' not in log:assert until(b,'fs run id=07',5)[0],log
wait(b,.5)
# Keypad catalog session resumes its own page; enter standby again.
tap(b,'EXIT',.3);tap(b,'EXIT',.3)
link.exchange("um b 0030",r"um ok b","um")
end=__import__("time").monotonic()+25
seen=[]
while True:
    line=link.read_line(end);seen.append(line)
    if line.startswith("flux live resumed "):break
assert "um idle" in seen and seen[-1].startswith("flux live resumed screen=0 "),seen
wait(b,.2)
assert b.tuned_hz()==hz
assert bytes(b.nor_mem)==old
assert all(v==0x22 for r,v in b.tx_watch if r==0x36)
print('Live return / Catalog rebuild / MON / NOR / PA PASS')
"""
    env=dict(os.environ)
    env["PYTHONPATH"]=os.pathsep.join([source,str(Path(source)/"tests"),str(ROOT/"tools"),env.get("PYTHONPATH","")])
    subprocess.run([sys.executable,"-c",script,r["image"],str(ROOT/"modules/portable/rx_status.c")],
                   cwd=source,env=env,check=True,timeout=180)
