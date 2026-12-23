"""Unqualified combined-phase/amplitude module: host-emulated scheduling ONLY."""
from pathlib import Path
import json,sys
import test_k6_i2s as emu
from test_k6_i2s import run,need_clang
from test_k6_ssb_pilot import FSK_BASE
ROOT=Path(__file__).resolve().parents[1]
SRC=str(ROOT/'c/k6/mod/ssb_fsk_polar_twotone.c')
sys.path.insert(0,str(ROOT/'tools'))
from ssb_k6_polar_amp_seq import generate

def base(tx):
    regs=dict(FSK_BASE)
    regs[0x30]=lambda _:0xc1fa if any(n=='tx_on' for n,*_ in tx.get('log',[])) and not any(n=='tx_off' for n,*_ in tx.get('log',[])) else 0xbff1
    return regs

@need_clang
def test_polar_200_deadlines_and_rf_restore(monkeypatch):
    tx={}
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    ret,said,after,writes=run(base(tx),src=SRC,level=3,rx_hz=446000000,tx=tx,
                              ticks_us=5,write_us=lambda reg,t:120 if reg==0x70 else (150 if reg==0x36 else 120))
    assert ret==82,(ret,said)
    steps=[(v,t) for r,v,t in tx['w'] if r==0x70][2:-1]
    assert len(steps)==200
    assert abs((steps[-1][1]-steps[0][1])-199*500)<150
    gains=[v for r,v in writes if r==0x36]
    assert gains[0]==0x22
    assert set(gains)<=set((0x22,0x1a,0x12))
    assert len(gains)>80
    assert not any(n=='tx_pa' and v for n,v,_ in tx['log'])
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]

@need_clang
def test_polar_overrun_safe_abort(monkeypatch):
    tx={}
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    ret,said,after,writes=run(base(tx),src=SRC,level=3,rx_hz=446000000,tx=tx,
                             ticks_us=5,write_us=lambda reg,t:120 if reg==0x70 else (470 if reg==0x36 else 120))
    assert ret==-8,(ret,said)
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]

@need_clang
def test_polar_refused_on_stock_host():
    tx={}
    ret,said,after,writes=run(base(tx),src=SRC,level=3,rx_hz=446000000,tx=tx,
                             ticks_us=5,write_us=120)
    assert ret==-10,(ret,said)
    assert tx['log'][-1][0]=='tx_off'

def test_quantized_sequence_is_supported_and_stable():
    cal=json.loads((ROOT/'tools/upstream_ssb/data/k6b_paoff_amp_coarse.json').read_text())
    seq,meta=generate(cal)
    assert set(seq)=={0x1a,0x12}
    assert len(seq)==200 and meta['transitions']==100
    assert meta['count']=={'0x1a':100,'0x12':100}
