"""Emulated PA-off amplitude-only 500Hz diagnostic, no physical RF qualification."""
from pathlib import Path
import pytest
import test_k6_i2s as emu
from test_k6_i2s import run,need_clang
from test_k6_ssb_pilot import BASE
from test_k6_ssb_exciter import Model
ROOT=Path(__file__).resolve().parents[1]
SRC=str(ROOT/'c/k6/mod/ssb_exciter_am500.c')

@need_clang
def test_am500_absolute_timing_readback_and_shutdown(monkeypatch):
    tx={}
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    ret,said,after,writes=run(BASE,src=SRC,level=3,rx_hz=446000000,
        tx=tx,fsk=Model(tx),ticks_us=5,read_us=80,
        write_us=lambda r,t:200 if r==0x36 else 120)
    assert ret==91,(ret,said)
    assert writes==[(0x36,0x22),(0x36,0x12)]+[
        (0x36,0x0a if i%2==0 else 0x12) for i in range(100)]
    times=[tm for r,v,tm in tx['w']][2:]
    assert abs(times[-1]-times[0]-99000)<150
    assert max(b-a for a,b in zip(times,times[1:]))<=1200
    assert not any(n=='tx_pa' and val for n,val,_ in tx['log'])
    assert [name for name,*_ in tx['log']]==['tx_on','tx_pa','tx_pa','tx_off']
    assert tx['log'][-1][2]-tx['log'][0][2]<600000

@need_clang
def test_am500_slow_write_aborts_and_dekeys(monkeypatch):
    tx={}
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    ret,said,after,writes=run(BASE,src=SRC,level=3,rx_hz=446000000,
        tx=tx,fsk=Model(tx),ticks_us=5,read_us=80,
        write_us=lambda r,t:1700 if r==0x36 else 120)
    assert ret!=91,(ret,said)
    assert tx['log'][-1][0]=='tx_off'

@need_clang
def test_am500_stock_host_denies_gain():
    tx={}
    ret,said,_,writes=run(BASE,src=SRC,level=3,rx_hz=446000000,tx=tx,fsk=Model(tx))
    assert ret!=91 and writes==[(0x36,0x22)]
    assert tx['log'][-1][0]=='tx_off'

@need_clang
def test_am500_wrong_frequency_cannot_key():
    tx={}
    ret,said,_,writes=run(BASE,src=SRC,level=3,rx_hz=146520000,tx=tx)
    assert ret==-1 and not tx.get('log')
