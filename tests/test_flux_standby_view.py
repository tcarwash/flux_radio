"""Shared K6-style standby semantics tested as native C, no radio."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def test_dual_vfo_shared_view_including_pending_edit(tmp_path):
    src = tmp_path / 'standby.c'
    src.write_text(r'''
#include <assert.h>
#include <string.h>
#include "c/common/flux_standby_view.h"
int main(void){
  flux_vfo_t v={.hz={439500000u,146520000u},.active=0,.step_index=0};
  flux_standby_view_t a;
  flux_standby_view(&v,&a);
  assert(!strcmp(a.line[0],"A>439.500"));
  assert(!strcmp(a.line[1],"B 146.520"));
  assert(a.active==0&&!a.editing&&!a.tuning);
  v.active=1;v.tuning=1;
  flux_standby_view(&v,&a);
  assert(!strcmp(a.line[0],"A 439.500"));
  assert(!strcmp(a.line[1],"B>146.520"));
  assert(a.active==1&&!a.editing&&a.tuning);
  v.edit_len=3;
  v.edit[0]='1';v.edit[1]='6';v.edit[2]='2';
  flux_standby_view(&v,&a);
  assert(!strcmp(a.line[1],"B>162.___"));
  assert(!strcmp(a.line[0],"A 439.500"));
  v.edit_len=6;
  memcpy(v.edit,"162550",6);
  flux_standby_view(&v,&a);
  assert(!strcmp(a.line[1],"B>162.550"));
  v.edit_len=7;
  flux_standby_view(&v,&a);
  assert(!a.editing&&!strcmp(a.line[1],"B>146.520"));
  flux_standby_view(0,&a);
  assert(!a.active&&!a.editing&&!a.line[0][0]&&!a.line[1][0]);
  flux_standby_view(&v,0);
  return 0;
}
''')
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(ROOT),
                    str(src),'-o',str(tmp_path/'test')],check=True)
    subprocess.run([str(tmp_path/'test')],check=True)


def test_uv21_dual_vfo_active_focus_real_linked_emulator():
    """Exercise the actual compiled RGB565 driver and the A/B keypad.

    No real radio or live serial device: this is a Unicorn-backed board
    simulation against a pinned upstream image. PX assertions intentionally
    inspect color-role focus rather than guessing font glyph locations.
    """
    import os
    import sys
    source=os.getenv('FLUX_UV21_REFERENCE')
    if not source:
        import pytest
        pytest.skip('requires pinned upstream checkout')
    sys.path.insert(0,str(ROOT/'tools'))
    import flux_uv21_reference as uv21
    image=uv21.build(source)
    assert image['flash_bytes']<57000 and not image['flash_allowed']
    script=r'''
import pathlib,subprocess,sys
from sim.uv21 import board
from test_uv21_surf import until,wait
p=pathlib.Path(sys.argv[1]); image=p.read_bytes()
nm=subprocess.check_output(['llvm-nm',str(p.with_suffix('.elf'))],text=True)
syms={parts[2]:int(parts[0],16) for line in nm.splitlines()
      if len(parts:=line.split())==3}
b=board.UV21Board(image,syms,band=[board.Station('test',439500000,-75)],noise_db=0)
assert 'boot done' in b.run(until='boot done',limit=300000000)
assert until(b,'flux home',5)[0]
wait(b,.45)
# A/B must be visually distinguished on native 128x160 RGB565.
assert b.lfb[20][0]==0x4e7b,('A focus',b.lfb[20][0])
assert b.lfb[80][0]==0x08c4,('B inactive',b.lfb[80][0])
assert b.lfb[60][120]==0x08c4,('RSSI area clear',b.lfb[60][120])
b.tap('AB',.15)
assert until(b,r'flux vfo slot=1',4)[0]
wait(b,.3)
assert b.lfb[20][0]==0x08c4,('A inactive',b.lfb[20][0])
assert b.lfb[80][0]==0x4e7b,('B focus',b.lfb[80][0])
assert b.tuned_hz()==146520000
b.tap('AB',.15)
assert until(b,r'flux vfo slot=0',4)[0]
wait(b,.3)
assert b.lfb[20][0]==0x4e7b and b.lfb[80][0]==0x08c4
assert all(not(v&0xf0 and v&0x0e) for r,v in b.tx_watch if r==0x30)
print('DUAL_VFO_LCD_FOCUS=PASS, A/B=PASS, RX_ONLY=PASS')
'''
    subprocess.run([sys.executable,'-c',script,image['image']],cwd=source,
                   check=True,timeout=85)
