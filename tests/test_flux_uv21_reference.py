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
    # Horizontal SURF, Designer RAM palette and bounded observational RX
    # evidence probe: explicit dev gate, separate from 60 KiB device cap.
    assert result["flash_bytes"] < 57000  # leaves >4 KiB flash free (priority memories)
    assert result["ram_remaining_bytes"] >= 2048  # before ISR/stack, not stack itself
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
assert 'flux_display_status' in syms and 'flux_uv21_home' in syms
b=board.UV21Board(image,syms,band=[board.Station('test',439500000,-70)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
m,out=until(b,r'flux home',5)
assert m,out[-600:]
wait(b,.5)
assert b.lfb[35][49]==0x08c4 and b.lfb[5][90]==0x24af
# Both large frequency bands, outline only on the active VFO.
assert b.lfb[20][0]!=0x08c4 and b.lfb[80][0]==0x08c4
assert any(px != 0x08c4 for row in b.lfb[22:42] for px in row[56:126])
assert any(px != 0x08c4 for row in b.lfb[82:102] for px in row[56:126])
assert b.lfb[4][99]!=0x24af # outlined battery silhouette
b.tap('MENU',.15) # launcher
assert until(b,'flux launcher',4)[0]
for _ in range(4):b.tap('DOWN',.15);wait(b,.2) # RX STATUS
b.tap('MENU',.15)
m,out=until(b,r'flux status hz=([0-9a-f]+) dbm=([0-9a-f]+)',4)
assert m,out[-600:]
assert int(m.group(1),16)==439500000
assert struct.unpack('>h',bytes.fromhex(m.group(2)))[0]==-70,m.group(0)
assert b.lfb[20][120]==0x24af and b.lfb[5][120]==0x08c4
b.tap('EXIT',.15) # launcher
wait(b,.5)
for _ in range(2):b.tap('DOWN',.15);wait(b,.2) # DEVICE INFO
b.tap('MENU',.15)
m,out=until(b,r'flux device',4)
assert m,out[-400:]
b.tap('EXIT',.15) # launcher
wait(b,.5)
b.tap('UP',.15) # WATERFALL
wait(b,.35) # emulate physical key release/debounce
b.tap('MENU',.15)
m,out=until(b,r'flux scan start hz=([0-9a-f]+)',5)
assert m,out[-400:]
assert int(m.group(1),16)==439500000
# Inspect a completed waterfall frame, not the next frame's clear phase.
colors=set()
for _ in range(4):
    assert until(b,'flux scan peaks',9)[0]
    colors={v for row in b.lfb[79:95] for v in row if v is not None}
    if len(colors)>3:break
assert len(colors)>3,colors
b.tap('EXIT',.15)
m,out=until(b,r'flux scan end frames=(\d+)',5)
assert m and int(m.group(1))>0,out[-400:]
wait(b,.45) # scanner relinquishes RF + launcher completes redraw
b.tap('EXIT',.15) # launcher to standby
wait(b,.55) # standby VFO repaint completes before another press
b.tap('EXIT',.15) # standby to SURF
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
# Dedicated launcher: UP six times from SETTINGS selects BACKLIGHT.
wait(b,.15)
b.tap('MENU',.15)
wait(b,.25)
for _ in range(6):
    b.tap('UP',.15);wait(b,.25)
for expected in (0,6,24,12):
    b.tap('MENU',.15)
    wait(b,.2)
    # Actual RAM timer setting, independent of the console log timing.
    assert light()==expected,(expected,light())
assert all(v==0x22 for r,v in b.tx_watch if r==0x36)
b.tap('EXIT',.15) # launcher -> standby
wait(b,.3)
b.tap('EXIT',.15) # standby -> SURF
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
assert b.lfb[19][1]==0x08c4
b.tap('MENU',.15) # launcher
wait(b,.3)
for _ in range(8):b.tap('DOWN',.15);wait(b,.25) # THEMES
wait(b,.25)
for theme_id,background in ((1,0x1000),(2,0x0029),(3,0x0000),(0,0x08c4)):
    b.tap('MENU',.15)
    wait(b,1.0) # allow full native RGB565 redraw to complete
    assert b.lfb[20][1]==background,(theme_id,hex(b.lfb[20][1]))
    if theme_id==3:
        # New dedicated launcher highlights the selected entry in white.
        assert b.lfb[25][120]==0xffff
b.tap('MENU',.15) # return to amber to test recolored waterfall
wait(b,.3)
assert b.lfb[20][1]==0x1000
for _ in range(3):b.tap('UP',.15);wait(b,.25) # WATERFALL
wait(b,.25)
b.tap('MENU',.15)
assert until(b,'flux scan start',7)[0]
# Native scan render alternates between completed and in-progress frames.
# Inspect immediately after a completed-frame log; never advance into
# the next frame's clearing phase before sampling the framebuffer.
colors=set()
for _ in range(4):
    assert until(b,'flux scan peaks',9)[0]
    colors={v for row in b.lfb[79:95] for v in row if v is not None}
    if len(colors)>=3:break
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
def action(key,expected):
    log=tap(b,key,.2)
    if expected not in log:
        m,rest=until(b,re.escape(expected),4)
        assert m,(log+rest)[-450:]
    return b.tuned_hz()
def toggle_vfo_mode():
    # Flux acts on VFO/MR keydown; upstream release events are ignored
    # so a short press cannot double-toggle the VFO tuning mode.
    addr=syms['station_vfo']+10
    was=b.mu.mem_read(addr,1)
    wait(b,.35) # let the new dual-VFO RGB565 line complete repaint
    tap(b,'VM',.25)
    for _ in range(20):
        if b.mu.mem_read(addr,1)!=was:return
        wait(b,.15)
    raise AssertionError('VFO/MR release event was never delivered')
# A/B selection and real tuning both operate through the physical RF adapter.
assert action('AB','flux vfo slot=1 hz=08bbb7c0')==146520000
wait(b,.35)
assert b.lfb[20][0]==0x08c4 and b.lfb[80][0]!=0x08c4
toggle_vfo_mode()
assert action('UP','flux vfo slot=1 hz=08bbcb48')==146525000
toggle_vfo_mode()
# Six out-of-band digits cannot change the radio.
for digit in '799999':
    tap(b,digit,.1)
action('MENU','flux vfo rejected')
assert b.tuned_hz()==146525000
tap(b,'EXIT',.2)  # cancel invalid entry
# Valid keypad programming commits atomically on MENU.
for digit in '162550':
    tap(b,digit,.1)
assert b.tuned_hz()==146525000
assert action('MENU','flux vfo slot=1 hz=09b050f0')==162550000
action('EXIT','surf MAR/WX 162.550 25k')
b.tap('0',1.3)
assert until(b,'flux home',5)[0]
assert b.tuned_hz()==162550000
# Both VFOs survive returning from SURF.
assert action('AB','flux vfo slot=0 hz=1a323ce0')==439500000
assert action('AB','flux vfo slot=1 hz=09b050f0')==162550000
assert all(v==0x22 for reg,v in b.tx_watch if reg==0x36)
"""
    subprocess.run([sys.executable, "-c", script, image],
                   cwd=source, check=True, timeout=115)


def test_uv21_native_battery_telemetry_and_audio_monitor_are_rx_only():
    """FM monitor uses upstream BK squelch save/restore; doesn't touch PA."""
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE")
    image=uv21.build(source)["image"]
    script = r"""
import pathlib,subprocess,sys
from sim.uv21 import board
from test_uv21_surf import until,wait,tap
p=pathlib.Path(sys.argv[1])
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={c[2]:int(c[0],16) for line in nm.splitlines()
      if len(c:=line.split())==3}
b=board.UV21Board(p.read_bytes(),syms,
    band=[board.Station('wx',162550000,-70)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
m,out=until(b,'flux home',5)
assert m,out[-500:]
m,out=until(b,r'flux health adc=(\d+) bars=(\d+) valid=(\d+) mon=0',5)
assert m,out[-500:]
raw,bars,valid=(int(x) for x in m.groups())
assert raw>=0 and 0<=bars<=4
assert b.regs.get(0x47)==0x6040 and b.pins.out(board.B,2)==0
saved={reg:b.regs.get(reg,0) for reg in (0x4d,0x4e,0x4f,0x78)}
# RX AUDIO is launcher entry 9, selected by UP7 from SETTINGS.
tap(b,'MENU',.15)
for _ in range(7):tap(b,'UP',.18)
tap(b,'MENU',.3)
wait(b,.3)
assert b.regs.get(0x47)==0x6140 and b.pins.out(board.B,2)==1
assert b.regs.get(0x4f)==0x7f7f
assert b.regs.get(0x78)==0
assert b.regs.get(0x36)==0x22
tap(b,'MENU',.3) # second press: experimental AUTO, no carrier
wait(b,.5)
assert b.regs.get(0x47)==0x6040 and b.pins.out(board.B,2)==0
assert all(b.regs.get(reg,0)==value for reg,value in saved.items())
tap(b,'MENU',.3) # third press: OFF
wait(b,.3)
assert b.regs.get(0x47)==0x6040 and b.pins.out(board.B,2)==0
# Monitor ON + exit to SURF is fail-closed, not a stuck loudspeaker.
tap(b,'MENU',.3)
wait(b,.3)
assert b.pins.out(board.B,2)==1
tap(b,'EXIT',.3) # launcher to standby
log=tap(b,'EXIT',.3) # standby to SURF
assert 'surf 70cm 439.500' in log,log
assert b.pins.out(board.B,2)==0
assert all(b.regs.get(reg,0)==value for reg,value in saved.items())
assert all(v==0x22 for reg,v in b.tx_watch if reg==0x36)
"""
    subprocess.run([sys.executable,"-c",script,image],
                   cwd=source,check=True,timeout=95)


def test_uv21_audio_monitor_suspends_during_waterfall_and_recovers():
    source=os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE")
    image=uv21.build(source)["image"]
    script=r"""
import pathlib,subprocess,sys
from sim.uv21 import board
from test_uv21_surf import until,wait,tap
p=pathlib.Path(sys.argv[1])
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={c[2]:int(c[0],16) for line in nm.splitlines() if len(c:=line.split())==3}
b=board.UV21Board(p.read_bytes(),syms,
    band=[board.Station('wx',441000000,-70)],noise_db=0)
b.nor_mem[0xf200:0xf206]=bytes([125,132,138,146,160,185])
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
m,out=until(b,r'flux health adc=(\d+) bars=(\d+) valid=1 mon=0',5)
assert m,out[-400:]
tap(b,'MENU',.15) # launcher
for _ in range(7):tap(b,'UP',.24) # RX AUDIO
tap(b,'MENU',.3)
wait(b,.2)
assert b.pins.out(board.B,2)==1 and b.regs.get(0x47)==0x6140
for _ in range(4):tap(b,'UP',.24) # WATERFALL
b.tap('MENU',.15)
m,out=until(b,'flux scan start',6)
assert m,out[-400:]
assert b.pins.out(board.B,2)==0 and b.regs.get(0x47)==0x6040
b.tap('EXIT',.15)
m,out=until(b,'flux scan end',5)
assert m,out[-500:]
wait(b,.4)
assert b.pins.out(board.B,2)==1 and b.regs.get(0x47)==0x6140
tap(b,'EXIT',.3) # launcher to standby
tap(b,'EXIT',.3) # standby to SURF
m,out=until(b,r'surf 70cm 439\.500',6)
assert m or b.tuned_hz()!=0,(m,out[-400:])
# SURF may legitimately open its own speaker on a decoded signal. What
# must be closed is the prior Flux monitor ownership flag.
assert b.mu.mem_read(syms['uv21_mon_on'],1)==b'\x00'
assert all(v==0x22 for reg,v in b.tx_watch if reg==0x36)
"""
    subprocess.run([sys.executable,"-c",script,image],cwd=source,check=True,timeout=95)


def test_uv21_experimental_auto_squelch_tracks_signal_and_never_keys_pa():
    """Real ARM firmware: carrier debounce/hysteresis, presets and VFO isolation."""
    source=os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE for real-image emulator")
    image=uv21.build(source)["image"]
    script=r"""
import pathlib,subprocess,sys
from sim.uv21 import board
from test_uv21_surf import until,wait,tap
p=pathlib.Path(sys.argv[1])
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={c[2]:int(c[0],16) for line in nm.splitlines() if len(c:=line.split())==3}
station=board.Station('bench carrier',441000000,-70,kind='carrier',enabled=False)
b=board.UV21Board(p.read_bytes(),syms,band=[station],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
# AUTO fixture has a carrier on 441 MHz. Start on that real RX
# frequency; the factory Flux VFO defaults to 439.500 MHz.
for key in '441000':tap(b,key,.2)
log=tap(b,'MENU',.25)
assert 'flux vfo slot=0 hz=1a492040' in log,log[-450:]
assert b.tuned_hz()==441000000
wait(b,.45) # initial VFO redraw completed before menu input
out=tap(b,'MENU',.35) # launcher
assert 'flux launcher' in out,out[-300:]
for _ in range(7):tap(b,'UP',.3) # RX AUDIO, second page row 1
assert b.lfb[39][120]==0x24af # actual selected RX AUDIO row
out=tap(b,'MENU',.3)  # OFF -> MON
assert b.mu.mem_read(syms['rx_audio_mode'],1)==b'\x01',out[-300:]
assert b.pins.out(board.B,2)==1
tap(b,'MENU',.2)  # MON -> AUTO (default threshold -100 dBm)
tap(b,'EXIT',.2) # launcher to VFO standby
wait(b,.8)
assert b.pins.out(board.B,2)==0 and b.regs.get(0x47)==0x6040
assert b.mu.mem_read(syms['rx_audio_mode'],1)==b'\x02'
station.enabled=True
wait(b,1.4)
assert b.pins.out(board.B,2)==1 and b.regs.get(0x47)==0x6140
station.enabled=False
wait(b,1.9)
assert b.pins.out(board.B,2)==0 and b.regs.get(0x47)==0x6040
# -95 dBm must remain muted at the stricter -90 dBm preset.
station.dbm=-95
station.enabled=True
tap(b,'#',.2) # -100 -> -90, rearm and clear prior gate
wait(b,1.35)
assert b.mu.mem_read(syms['rx_sql_index'],1)==b'\x02'
assert b.pins.out(board.B,2)==0
tap(b,'#',.2) # -90 -> -110
wait(b,1.35)
assert b.mu.mem_read(syms['rx_sql_index'],1)==b'\x00'
assert b.pins.out(board.B,2)==1
# Switching VFO must close auto audio before retune, then may reopen
# only after consecutive samples on the *new* frequency.
tap(b,'AB',.2)
assert b.tuned_hz()==146520000
wait(b,1.2)
assert b.pins.out(board.B,2)==0
tap(b,'AB',.2)
assert b.tuned_hz()==441000000
wait(b,1.5)
assert b.pins.out(board.B,2)==1
tap(b,'EXIT',.2)
assert b.mu.mem_read(syms['uv21_mon_on'],1)==b'\x00'
assert all(v==0x22 for reg,v in b.tx_watch if reg==0x36)
"""
    subprocess.run([sys.executable,"-c",script,image],
                   cwd=source,check=True,timeout=145)


def test_uv21_shared_surf_peaks_confirm_on_actual_arm_image():
    """A linked UV-21 image uses the K6 peak policy and a real settled RF read.

    This verifies the temporary diagnostic, not full SURF app parity.
    It never flashes, keys PA, or writes factory storage.
    """
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE for actual ARM image emulation")
    image = uv21.build(source)["image"]
    script = r"""
import pathlib,re,subprocess,sys
from sim.uv21 import board
from test_uv21_surf import until,wait
p=pathlib.Path(sys.argv[1])
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={c[2]:int(c[0],16) for line in nm.splitlines() if len(c:=line.split())==3}
b=board.UV21Board(p.read_bytes(),syms,
    band=[board.Station('carrier',439500000,-70)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
b.tap('MENU',.15) # launcher
wait(b,.3)
for _ in range(5):b.tap('DOWN',.15);wait(b,.22) # WATERFALL
b.tap('MENU',.15)
assert until(b,'flux scan start',5)[0]
# Observe the completed frame receipt before a later sweep clears the
# immediate-mode marker area. Large emulator steps can land mid-redraw.
m,out=until(b,r'flux scan peaks floor_absdbm=(\d+) confirmed=(\d+) remembered=(\d+) immediate=\d+\r?\n',8,chunk=100000)
assert m,out[-500:]
assert 100<=int(m.group(1))<=150,m.group(0)
assert int(m.group(2))>=1,m.group(0)   # settled carrier confirmation
assert int(m.group(3))>=1,m.group(0)   # common retained record
assert any(b.lfb[98][x]==0x4e7b for x in range(1,128)), b.lfb[98]
assert not b.pins.out(board.B,2)  # speaker amplifier remains disabled
assert b.regs.get(0x47)==0x6040
b.tap('EXIT',.15)
assert until(b,r'flux scan end frames=(\d+)',6)[0]
assert b.tuned_hz()==439500000
assert all(v==0x22 for r,v in b.tx_watch if r==0x36) # PA never armed
# A no-carrier receiver must not invent a confirmed signal or marker.
quiet=board.UV21Board(p.read_bytes(),syms,band=[],noise_db=0)
assert 'boot done' in quiet.run(until='boot done',limit=300000000)
assert until(quiet,'flux home',5)[0]
quiet.tap('MENU',.15) # launcher
wait(quiet,.3)
for _ in range(5):quiet.tap('DOWN',.15);wait(quiet,.22)
quiet.tap('MENU',.15)
assert until(quiet,'flux scan start',5)[0]
m,out=until(quiet,r'flux scan peaks floor_absdbm=(\d+) confirmed=(\d+) remembered=(\d+)',8)
assert m,out[-500:]
assert m.group(2)=='0' and m.group(3)=='0',m.group(0)
assert not quiet.pins.out(board.B,2)
assert all(v==0x22 for r,v in quiet.tx_watch if r==0x36)
"""
    subprocess.run([sys.executable, "-c", script, image],
                   cwd=source, check=True, timeout=95)


def test_uv21_shared_surf_immediate_pulse_confirmation_on_linked_arm():
    """Carrier keys after quiet sweep; the SAME shared K6 rise/push policy
    catches it during sweep, and remembered caret survives an unkey.

    Physical transmitter and speaker amplifier remain disabled. This is
    synthetic signal input into compiled Cortex-M4 firmware, not RF proof.
    """
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE for real linked-image test")
    image = uv21.build(source)["image"]
    script = r"""
import pathlib,sys,subprocess
from sim.uv21 import board
from test_uv21_surf import until,wait
p=pathlib.Path(sys.argv[1])
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={w[2]:int(w[0],16) for line in nm.splitlines() if len(w:=line.split())==3}
carrier=board.Station('onset',439500000,-70,kind='carrier',enabled=False)
b=board.UV21Board(p.read_bytes(),syms,band=[carrier],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
b.tap('MENU',.15) # launcher
wait(b,.3)
for _ in range(5):b.tap('DOWN',.15);wait(b,.22) # WATERFALL
b.tap('MENU',.15)
assert until(b,'flux scan start',5)[0]
pat=r'flux scan peaks floor_absdbm=(\d+) confirmed=(\d+) remembered=(\d+) immediate=(\d+)'
def frame():
    m,out=until(b,pat,8,chunk=100000) # avoid stepping deep into the next sweep
    assert m,out[-300:]
    return tuple(int(m.group(i)) for i in range(1,5))
assert frame()[2:]==(0,0) # at least one complete quiet sweep
carrier.enabled=True
rising=[]
for _ in range(4):
    rising.append(frame())
    if rising[-1][3]:break
assert any(v[3]>0 for v in rising),rising # a settled hit *during* sweep
assert max(v[3] for v in rising)<=4 # shared K6 settle budget
carrier.enabled=False
memory=[frame() for _ in range(4)]
assert any(v[2]>0 for v in memory),memory
assert not b.pins.out(board.B,2)
assert b.regs.get(0x47)==0x6040
assert all(v==0x22 for r,v in b.tx_watch if r==0x36)
"""
    subprocess.run([sys.executable, "-c", script, image], cwd=source,
                   check=True, timeout=95)


def test_uv21_shared_surf_refinement_hint_is_receive_only():
    """A real linked UV-21 image reports K6's shared lens-refinement hint.

    The hint does not retune or open the audio/PA. This is emulated RF,
    not evidence of physical side-key or SURF interaction parity.
    """
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE for linked ARM emulation")
    image = uv21.build(source)["image"]
    script = r"""
import pathlib,subprocess,sys
from sim.uv21 import board
from test_uv21_surf import until,wait
p=pathlib.Path(sys.argv[1])
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={v[2]:int(v[0],16) for line in nm.splitlines() if len(v:=line.split())==3}
b=board.UV21Board(p.read_bytes(),syms,
    band=[board.Station('offset',439515000,-70,width_hz=3000)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
b.tap('MENU',.15) # launcher
wait(b,.3)
for _ in range(5):b.tap('DOWN',.15);wait(b,.22) # WATERFALL
b.tap('MENU',.15)
assert until(b,'flux scan start',5)[0]
m,out=until(b,r'flux scan refine candidate_hz=([0-9a-f]+)',8)
assert m,out[-400:]
assert abs(int(m.group(1),16)-439515000)<=5000,m.group(0)
assert not b.pins.out(board.B,2)
assert all(v==0x22 for r,v in b.tx_watch if r==0x36)
b.tap('EXIT',.15)
assert until(b,r'flux scan end frames=(\d+)',5)[0]
assert b.tuned_hz()==439500000
assert not b.pins.out(board.B,2)
"""
    subprocess.run([sys.executable, "-c", script, image], cwd=source,
                   check=True, timeout=100)


def test_uv21_real_surf_frequency_axis_is_horizontal_with_history_below():
    """Use the real upstream SURF engine, not the temporary Flux diagnostic.

    Emulated carrier 15 kHz above the current center must be to the
    RIGHT of the center in both spectrum and history. Text stays upright.
    """
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE to pinned ARM firmware checkout")
    image = uv21.build(source)["image"]
    script = r"""
import pathlib,subprocess,sys
from sim.uv21 import board
from test_uv21_surf import until,wait,tap
from test_uv21_mod import send
import binascii
p=pathlib.Path(sys.argv[1])
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={a[2]:int(a[0],16) for line in nm.splitlines() if len(a:=line.split())==3}
b=board.UV21Board(p.read_bytes(),syms,
    band=[board.Station('offset',439515000,-70,width_hz=3000)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
assert 'surf 70cm 439.500' in tap(b,'EXIT',.3)
wait(b,2.5)
pix=b.screen_rgb()
assert len(pix)==160 and all(len(row)==128 for row in pix)
# Horizontal bars extend upward from y=90 and the carrier is right of x=63.
# Reject a mistaken reintroduction of vertical x-length bars/y-bin layout.
bright=lambda p: p[0] > 110 and p[1] > 110
signal_right=sum(bright(pix[y][x]) for y in range(42,90) for x in range(70,90))
signal_left=sum(bright(pix[y][x]) for y in range(42,90) for x in range(5,30))
assert signal_right > 15,(signal_right,signal_left)
assert signal_right > signal_left * 4,(signal_right,signal_left)
# History runs down the display, following the same horizontal frequency.
assert len({pix[y][74] for y in range(106,149)}) >= 2
assert any(pix[y][x] != pix[y][10] for y in range(106,113) for x in range(72,86))
# Native SURF uses the active Flux palette, including large frequency digits.
assert b.lfb[0][0]==0x24af
assert any(v==0xf7bf for row in b.lfb[10:30] for v in row)
# Live palette update while SURF owns the display: unchanged RF center,
# new header/background and valid history without exiting/re-entering SURF.
raw=bytes.fromhex('1000 ffff 07e0 7bef ffe0 f800 fc00')
cmd='th set '+raw.hex()+' '+format(binascii.crc_hqx(raw,0),'04x')
send(b,cmd,want=r'th ok custom')
wait(b,1.2)
assert b.lfb[0][0]==0x07e0 and b.lfb[40][126]==0x1000
assert any(v==0xffff for row in b.lfb[10:30] for v in row)
send(b,'th reset',want=r'th ok reset')
wait(b,1.2)
assert b.lfb[0][0]==0x24af and b.lfb[40][126]==0x08c4
assert all(v == 0x22 for r,v in b.tx_watch if r==0x36)
assert not b.pins.out(board.B,2)
"""
    subprocess.run([sys.executable, "-c", script, image], cwd=source,
                   check=True, timeout=115)


def test_uv21_designer_ram_palette_uart_over_real_firmware():
    """Actual linked Cortex-M4, native USART parser, LCD pixels and RF idle.

    No device connected, no flash write.  Only emulator serial bytes.
    """
    source=os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE for native image emulation")
    from flux_theme_uart import command_from_palette,rgb565
    from flux_theme_design import DEFAULT_PALETTE
    result=uv21.build(source)
    cmd=command_from_palette(DEFAULT_PALETTE)
    expected_bg=rgb565(DEFAULT_PALETTE["background"])
    expected_accent=rgb565(DEFAULT_PALETTE["accent"])
    script=r"""
import pathlib,subprocess,sys
from sim.uv21 import board
from test_uv21_surf import until,wait
from test_uv21_mod import send
p=pathlib.Path(sys.argv[1]);cmd=sys.argv[2]
bg=int(sys.argv[3]);accent=int(sys.argv[4])
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
symbols={q[2]:int(q[0],16) for line in nm.splitlines()
         if len(q:=line.split())==3}
b=board.UV21Board(p.read_bytes(),symbols,
    band=[board.Station('carrier',441000000,-73)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,r'flux home',5)[0]
wait(b,.3)
assert b.lfb[19][1]==0x08c4
got,_=send(b,'th ?',want=r'th status id=0 custom=0')
assert 'custom=0' in got
assert b.lfb[19][1]==0x08c4
# Corrupted checksum does not alter any palette bytes or redraw the LCD.
bad=cmd[:-1]+('0' if cmd[-1]!='0' else '1')
got,_=send(b,bad,want=r'th bad crc')
assert got=='th bad crc'
wait(b,.2)
assert b.lfb[19][1]==0x08c4
got,_=send(b,'th set 0000',want=r'th bad format')
assert got=='th bad format'
assert b.lfb[19][1]==0x08c4
# Correct complete verified command changes RAM and the visible real UI.
got,_=send(b,cmd,want=r'th ok custom')
assert got=='th ok custom'
wait(b,.25)
assert b.lfb[19][1]==bg,(hex(b.lfb[19][1]),hex(bg))
assert b.lfb[3][1]==accent,(hex(b.lfb[3][1]),hex(accent))
got,_=send(b,'th ?',want=r'th status id=4 custom=1')
assert 'custom=1' in got
# Native selector keeps all four factory palettes, selecting default
# after a Designer preview; it never overwrites stored settings.
b.tap('MENU',.15) # launcher
wait(b,.3)
for _ in range(8):b.tap('DOWN',.15);wait(b,.25) # THEMES
b.tap('MENU',.15)
assert until(b,r'flux theme id=0',5)[0]
wait(b,.2)
assert b.lfb[20][1]==0x08c4
send(b,cmd,want=r'th ok custom')
wait(b,.2)
assert b.lfb[20][1]==bg
send(b,'th reset',want=r'th ok reset')
wait(b,.2)
assert b.lfb[20][1]==0x08c4
got,_=send(b,'um ?',want=r'um abi=2 room=3000')
assert got.startswith('um abi=2 room=3000')
assert all(v==0x22 for r,v in b.tx_watch if r==0x36)
assert not b.pins.out(board.B,2)
"""
    subprocess.run([sys.executable,"-c",script,result["image"],cmd,
                    str(expected_bg),str(expected_accent)],
                   cwd=source,check=True,timeout=95)


def test_uv21_spectrum_arena_handoff():
    """Scan twice, return to SURF, and run the existing emulator hello module."""
    source = os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE for linked emulator")
    result = uv21.build(source)
    assert result["ram_remaining_bytes"] >= 3200
    script = r"""
import pathlib, subprocess, sys
from sim.uv21 import board
from modem import picmod
from test_uv21_mod import upload, MOD, signed, uv21mod, send
from test_uv21_surf import until, wait
p=pathlib.Path(sys.argv[1])
syms={v[2]:int(v[0],16) for line in subprocess.check_output(
    ['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines() if len(v:=line.split())==3}
b=board.UV21Board(picmod.key_image(p.read_bytes(),board.KEY),syms,
    band=[board.Station('carrier',439500000,-70)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
wait(b,.4)
b.tap('MENU',.15) # launcher
wait(b,.3)
for _ in range(5):b.tap('DOWN',.15);wait(b,.22) # WATERFALL
wait(b,.3)
for _ in range(2):
    b.tap('MENU',.15)
    assert until(b,'flux scan start',5)[0]
    m,out=until(b,r'flux scan peaks floor_absdbm=(\d+) confirmed=(\d+) remembered=(\d+)',8)
    assert m and int(m.group(2))>0,out[-500:]
    b.tap('EXIT',.15)
    assert until(b,'flux scan end',6)[0]
    wait(b,.3)
    assert b.tuned_hz()==439500000
    assert send(b,'um ?',r'um abi=2 room=3000')[0]=='um abi=2 room=3000'
b.tap('EXIT',.15) # launcher to standby
wait(b,.3)
b.tap('EXIT',.15) # standby to SURF
assert until(b,r'surf 70cm 439\.500',6)[0]
ret,_=upload(b,signed(uv21mod.build(str(pathlib.Path(MOD)/'hello.c'))))
assert ret==0x4829
print('two spectrum sessions, SURF return and emulator module handoff passed',flush=True)
"""
    subprocess.run([sys.executable,"-c",script,result["image"]],
                   cwd=source,check=True,timeout=120)


def test_uv21_explore_live_observations():
    """Real linked scanner feeds measured overs, not cached SURF markers."""
    source=os.environ.get("FLUX_UV21_REFERENCE")
    if not source:
        pytest.skip("set FLUX_UV21_REFERENCE")
    r=uv21.build(source)
    assert r["flash_bytes"]<57000 and r["ram_remaining_bytes"]>=3200
    script=r"""
import pathlib,subprocess,sys
from sim.uv21 import board
from test_uv21_surf import until,wait,tap
from test_uv21_mod import send
p=pathlib.Path(sys.argv[1])
syms={v[2]:int(v[0],16) for line in subprocess.check_output(
    ['llvm-nm',str(p.with_suffix('.elf'))],text=True).splitlines() if len(v:=line.split())==3}
carrier=board.Station('test',442000000,-70,width_hz=1000,enabled=False)
b=board.UV21Board(p.read_bytes(),syms,band=[carrier],noise_db=0)
old=bytes(b.nor_mem)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
wait(b,.4)
for k in '442000':tap(b,k,.1)
tap(b,'MENU',.2)
assert b.tuned_hz()==442000000
tap(b,'MENU',.15) # launcher
for _ in range(6):tap(b,'DOWN',.15) # DEVICE INFO
b.tap('MENU',.15);assert until(b,'flux device',4)[0]
wait(b,.3)
b.tap('4',.15);assert until(b,'flux explore start',5)[0]
def frame():
    m,out=until(b,r'flux scan peaks floor_absdbm=\d+ confirmed=\d+ remembered=\d+ immediate=\d+',8)
    assert m,out[-500:]
    return out
frame()
carrier.enabled=True
for _ in range(3):
    assert 'flux explore over' not in frame()
carrier.enabled=False
logs=''.join(frame() for _ in range(3))
assert logs.count('flux explore over')==1,logs[-900:]
b.tap('EXIT',.15)
m,out=until(b,r'flux explore results count=(\d+)',5)
assert m and int(m.group(1))>=1,out[-500:]
m,out=until(b,r'flux explore row hz=([0-9a-f]+) overs=(\d+)',4)
assert m and abs(int(m.group(1),16)-442000000)<=5000 and int(m.group(2))==1,out[-700:]
wait(b,.3)
b.tap('EXIT',.15);wait(b,.6)
assert b.tuned_hz()==442000000
assert send(b,'um ?',r'um abi=2 room=3000')[0]=='um abi=2 room=3000'
assert bytes(b.nor_mem)==old
assert all(v==0x22 for reg,v in b.tx_watch if reg==0x36)
print('settled carrier tracking, single over, ranked view and safe return passed',flush=True)
"""
    subprocess.run([sys.executable,"-c",script,r["image"]],cwd=source,check=True,timeout=120)
