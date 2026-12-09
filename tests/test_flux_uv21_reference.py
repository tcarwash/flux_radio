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
    assert result["flash_bytes"] < 33000
    assert result["build_id"].startswith("flux-")
    assert result["build_id"].encode() in Path(result["image"]).read_bytes()
    script = r"""
import pathlib,subprocess,sys,struct
from sim.uv21 import board
from modem import picmod
p=pathlib.Path(sys.argv[1])
image=p.read_bytes()
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={l.split()[2]:int(l.split()[0],16) for l in nm.splitlines() if len(l.split())==3}
assert not any(n.startswith(('uv21_sotto','sp_init','sp_play','sp_packet')) for n in syms)
from test_uv21_mod import send,upload,MOD,signed,uv21mod
from test_uv21_surf import until,wait
b=board.UV21Board(picmod.key_image(image,board.KEY),syms)
assert 'boot done' in b.run(until='boot done',limit=300000000)
m,out=until(b,'flux home',5)
assert m,out[-400:]
got,_=send(b,'um s 1A46B680 0001')
assert got.startswith('um bad sotto-disabled')
got,_=send(b,'um ?',r'um abi=\S+ room=\S+')
assert got=='um abi=2 room=3000'
ret,_=upload(b,signed(uv21mod.build(str(pathlib.Path(MOD)/'hello.c'))))
assert ret==0x4829
# Real linked shared display and RF code, not SVG/host stubs.
assert 'flux_display_status' in syms and 'flux_uv21_status' in syms
b=board.UV21Board(image,syms,band=[board.Station('test',439500000,-70)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
m,out=until(b,r'flux home',5)
assert m,out[-600:]
wait(b,.5)
assert b.lfb[35][120]==0x08c4 and b.lfb[5][120]==0x24af
assert any(px != 0x08c4 for row in b.lfb[26:46] for px in row[8:80])
b.tap('MENU',.15)
m,out=until(b,r'flux status hz=([0-9a-f]+) dbm=([0-9a-f]+)',4)
assert m,out[-600:]
assert int(m.group(1),16)==439500000
assert struct.unpack('>h',bytes.fromhex(m.group(2)))[0]==-70,m.group(0)
assert b.lfb[20][120]==0x24af and b.lfb[5][120]==0x08c4
b.tap('EXIT',.15)
wait(b,.5)
b.tap('DOWN',.15)
wait(b,.5)
b.tap('DOWN',.15)
wait(b,.5)
b.tap('MENU',.15)
m,out=until(b,r'flux device',4)
assert m,out[-400:]
b.tap('EXIT',.15)
wait(b,.5)
b.tap('UP',.15)  # move from RADIO INFO to WATERFALL
wait(b,.5)
b.tap('MENU',.15)
m,out=until(b,r'flux scan start hz=([0-9a-f]+)',5)
assert m,out[-400:]
assert int(m.group(1),16)==439500000
wait(b,.6)  # real scan samples into the common C color waterfall
colors={v for row in b.lfb[79:95] for v in row if v is not None}
assert len(colors)>=3,colors
b.tap('EXIT',.15)
m,out=until(b,r'flux scan end frames=(\d+)',5)
assert m and int(m.group(1))>0,out[-400:]
b.tap('EXIT',.15)
m,out=until(b,r'surf 70cm 439\.500',5)
assert m,out[-600:]
assert all(not(v&0x00f0 and v&0x000e) for r,v in b.tx_watch if r==0x30)
"""
    subprocess.run([sys.executable,"-c",script,result["image"]],cwd=source,check=True,timeout=90)


def test_uv21_bundle_is_reproducible_and_nonflashing(tmp_path):
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE")
    result=uv21.bundle(source,tmp_path/"image")
    assert not result["radio_writes"] and not result["flash_allowed"]
    assert not result["stock_restore_verified"] and not result["module_key_applied"]
    binary=(tmp_path/"image"/"firmware.bin").read_bytes()
    assert result["flash_bytes"]==len(binary)
    assert result["build_id"].startswith("flux-")
    assert result["build_id"].encode() in binary
    assert (tmp_path/"image"/"firmware.elf").stat().st_size > len(binary)
    assert __import__("hashlib").sha256(binary).hexdigest()==result["sha256"]
    assert __import__("json").loads((tmp_path/"image"/"receipt.json").read_text())["abi"]=="U2M"
    with pytest.raises(ValueError,match="already exists"):
        uv21.bundle(source,tmp_path/"image")


def test_uv21_backlight_starts_60s_and_cycles_without_flash_writes():
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE")
    result=uv21.build(source)
    script=r"""
import pathlib,subprocess,sys,struct
from sim.uv21 import board
from test_uv21_surf import until,wait
p=pathlib.Path(sys.argv[1])
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={l.split()[2]:int(l.split()[0],16) for l in nm.splitlines() if len(l.split())==3}
b=board.UV21Board(p.read_bytes(),syms)
b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
def light():return struct.unpack('<I',b.mu.mem_read(syms['surf_backlight_time'],4))[0]
assert light()==12,light()  # 60 seconds, regardless of stock NOR setting
assert b.pins.out(board.F,7)
# Exercise five seconds of virtual time using an injected RAM-only policy:
# this checks the foreground timer without simulating a whole minute.
b.mu.mem_write(syms['surf_backlight_time'],struct.pack('<I',1))
wait(b,5.6)
assert not b.pins.out(board.F,7)
# Any key relights the LCD, and can still navigate the Flux menu.
b.tap('UP',.15)
wait(b,.2)
assert b.pins.out(board.F,7)
b.mu.mem_write(syms['surf_backlight_time'],struct.pack('<I',12))
# UP at first menu entry wraps directly to backlight on the fifth row
wait(b,.15)
for expected in (0,6,24,12):
    b.tap('MENU',.15)
    m,out=until(b,r'flux backlight seconds=(\d+)',3)
    assert m,(expected,out[-400:])
    assert light()==expected,(expected,light())
    wait(b,.15)
assert all(v==0x22 for r,v in b.tx_watch if r==0x36)
b.tap('EXIT',.15)
assert until(b,r'surf 70cm 439\.500',5)[0]
"""
    subprocess.run([sys.executable,"-c",script,result["image"]],
                   cwd=source,check=True,timeout=70)


def test_uv21_theme_menu_cycles_shared_rgb565_palettes_and_waterfall():
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE for native image emulation")
    image = uv21.build(source)["image"]
    script=r"""
import pathlib,subprocess,sys
from sim.uv21 import board
from test_uv21_surf import until,wait
p=pathlib.Path(sys.argv[1])
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={a[2]:int(a[0],16) for line in nm.splitlines()
      if len(a:=line.split())==3}
b=board.UV21Board(p.read_bytes(),syms,
                  band=[board.Station('test',439500000,-70)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,r'flux home',5)[0]
wait(b,.3)
assert b.lfb[20][1]==0x08c4
b.tap('UP',.15) # LIGHT
wait(b,.25)
b.tap('UP',.15) # THEME
wait(b,.25)
for theme_id,background in ((1,0x1000),(2,0x0029),(3,0x0000),(0,0x08c4)):
    b.tap('MENU',.15)
    m,out=until(b,r'flux theme id=(\d+)',5)
    assert m,(theme_id,out[-400:])
    assert int(m.group(1))==theme_id
    wait(b,.25)
    assert b.lfb[20][1]==background,(theme_id,hex(b.lfb[20][1]))
    if theme_id==3:
        assert b.lfb[1][1]==0xffff
b.tap('MENU',.15) # return to amber to test recolored waterfall
assert until(b,r'flux theme id=1',5)[0]
b.tap('DOWN',.15) # LIGHT
wait(b,.25)
b.tap('DOWN',.15) # RX STATUS
wait(b,.25)
b.tap('DOWN',.15) # WATERFALL
wait(b,.25)
b.tap('MENU',.15)
assert until(b,'flux scan start',7)[0]
wait(b,.6)
colors={v for row in b.lfb[79:95] for v in row if v is not None}
assert len(colors)>=3,colors
assert 0x1000 in colors,colors
b.tap('EXIT',.15)
assert until(b,r'flux scan end frames=(\d+)',7)[0]
assert all(v==0x22 for r,v in b.tx_watch if r==0x36)
"""
    subprocess.run([sys.executable,"-c",script,image],
                   cwd=source,check=True,timeout=90)


def test_uv21_real_image_vfo_edit_tune_and_surf_roundtrip():
    """Run the linked Cortex-M4 image against the UV-21 emulated RF/keys."""
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE for pinned real-image emulator")
    image = uv21.build(source)["image"]
    script = r"""
import pathlib,re,subprocess,sys
from sim.uv21 import board
from test_uv21_surf import until,wait,tap
p=pathlib.Path(sys.argv[1])
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={c[2]:int(c[0],16) for line in nm.splitlines()
      if len(c:=line.split())==3}
b=board.UV21Board(p.read_bytes(),syms,
    band=[board.Station('wx',162550000,-72)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
# A/B selection and real tuning both operate through the physical RF adapter.
log=tap(b,'AB',.2)
assert 'flux vfo slot=1 hz=08bbb7c0' in log,log
assert b.tuned_hz()==146520000
tap(b,'VM',.2)
log=tap(b,'UP',.2)
assert 'flux vfo slot=1 hz=08bbcb48' in log,log
assert b.tuned_hz()==146525000
tap(b,'VM',.2)
# Six out-of-band digits cannot change the radio.
for digit in '799999':
    tap(b,digit,.1)
log=tap(b,'MENU',.2)
assert 'flux vfo rejected' in log,log
assert b.tuned_hz()==146525000
tap(b,'EXIT',.2)  # cancel invalid entry
# Valid keypad programming commits atomically on MENU.
for digit in '162550':
    tap(b,digit,.1)
assert b.tuned_hz()==146525000
log=tap(b,'MENU',.2)
assert 'flux vfo slot=1 hz=09b050f0' in log,log
assert b.tuned_hz()==162550000
log=tap(b,'EXIT',.2)
assert 'surf MAR/WX 162.550 25k' in log,log
b.tap('0',1.3)
assert until(b,'flux home',5)[0]
assert b.tuned_hz()==162550000
# Both VFOs survive returning from SURF.
log=tap(b,'AB',.2)
assert 'flux vfo slot=0 hz=1a323ce0' in log,(log,b.tuned_hz())
assert b.tuned_hz()==439500000
log=tap(b,'AB',.2)
assert 'flux vfo slot=1 hz=09b050f0' in log,log
assert b.tuned_hz()==162550000
assert all(v==0x22 for reg,v in b.tx_watch if reg==0x36)
"""
    subprocess.run([sys.executable, "-c", script, image],
                   cwd=source, check=True, timeout=115)
