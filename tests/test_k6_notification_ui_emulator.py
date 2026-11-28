"""Synthetic notification shelf on a real Cortex-M0 LCD/keypad emulator.

This is a test fixture ONLY. No resident mailbox ABI, radio notifications,
module installation, serial device, TX/PTT, or standby hardware is used.
"""
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_k6_i2s import START, need_clang, run
from modem import k6mod

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'tests/data/k6/notification_view_emu.c'


def taps(keys, start=500_000,gap=350_000,hold=110_000):
    return [(start+i*gap,start+i*gap+hold,k) for i,k in enumerate(keys)]


def play(keys,level=6,power_off_us=None):
    code,entry=k6mod.build(str(SRC))
    keys_out=taps(keys)
    lcd,tx={},{}
    ret,said,regs,writes=run({**START,0x47:0x6140},code=(code,entry),level=level,
       lcd=lcd,keypad=keys_out,keys=[(start,end) for start,end,k in keys_out],
       spare=6000,tx=tx,count=100_000_000,paint=True,power_off_us=power_off_us)
    return ret,said,regs,writes,lcd,tx


@need_clang
def test_fixture_links_small_m0_and_is_not_catalog_module():
    code,entry=k6mod.build(str(SRC))
    assert entry==16
    assert 1500<len(code)<5000
    assert len(code)+48+1040<11776
    assert b'INBOX DEMO' in code
    assert not (ROOT/'c/k6/mod/notification_view_emu.c').exists()
    assert not (ROOT/'local-modules/notification-view-emu').exists()


@need_clang
def test_synthetic_notices_render_without_any_auto_action():
    ret,said,regs,writes,lcd,tx=play('X')
    assert ret==0
    assert said==['notif ui synthetic start','notif ui synthetic exit']
    frames=lcd['frames']
    assert any(f['text'][0]=='INBOX DEMO / NO LIVE' for f in frames)
    assert any('ITEM 1/3' in f['text'][1] for f in frames)
    assert any('SYSTEM ERROR' in f['text'][2] for f in frames)
    assert any('SERIAL BUSY' in f['text'][3] for f in frames)
    assert any('U/D 1ACK 2OPEN' in f['text'][5] for f in frames)
    assert all(len(line)<=21 for f in frames for line in f['text'])
    assert lcd['st']['stack']<1500
    assert not tx.get('log') and not tx.get('w')
    assert regs[0x47]==0x6140
    assert all(reg!=0x5F for reg,value in writes)


@need_clang
def test_synthetic_navigation_authorized_intents_and_rejected_open():
    ret,said,regs,writes,lcd,tx=play('2D2U3D1D4X')
    assert ret==0
    assert said[0]=='notif ui synthetic start'
    assert said[-1]=='notif ui synthetic exit'
    assert said.count('notif denied')==1
    assert said.count('notif intent open')==1
    assert said.count('notif intent recheck')==1
    assert said.count('notif intent ack')==1
    assert said.count('notif intent dismiss')==1
    assert not any('tx_on' in log for log in said)
    frames=lcd['frames']
    assert any('FROM K7ABC' in f['text'][2] for f in frames)
    assert any('CQ TEST MESSAGE' in f['text'][3] for f in frames)
    assert any('MODEM STATUS' in f['text'][2] for f in frames)
    assert any('INTENT ONLY: NO RUN' in f['text'][4] for f in frames)
    assert any('ACTION NOT ALLOWED' in f['text'][4] for f in frames)
    assert any('ITEM 1/2' in f['text'][1] or 'ITEM 2/2' in f['text'][1] for f in frames)
    assert not tx.get('log') and not tx.get('w')


@need_clang
def test_unavailable_screen_api_rejects_without_producers():
    code,entry=k6mod.build(str(SRC))
    ret,said,_,_=run({**START},code=(code,entry),level=5,count=200_000)
    assert ret==-3
    assert said==[]


@need_clang
def test_power_switch_guard_exits_notification_demo():
    ret,said,_,_,lcd,tx=play('',power_off_us=1_000_000)
    assert ret==0
    assert 'notif ui synthetic exit' in said
    assert not tx.get('log') and not tx.get('w')
