"""Guarded, bounded K6B PA-off 4-code calibration module emulator tests."""
from pathlib import Path
import sys,pytest
import test_k6_i2s as emu
from test_k6_i2s import need_clang,run
from test_k6_ssb_pilot import BASE
from test_k6_ssb_exciter import Model
ROOT=Path(__file__).resolve().parents[1]
SOURCE=str(ROOT/'c/k6/mod/ssb_exciter_complex_gain_cal.c')

@need_clang
def test_guarded_complex_gain_cal_coverage(monkeypatch):
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    tx={};model=Model(tx)
    result,said,after,writes=run(BASE,src=SOURCE,level=3,tx=tx,rx_hz=446000000,
                                 fsk=model,
                                 ticks_us=5,read_us=80,write_us=lambda reg,t:200 if reg==0x36 else 100)
    assert result==87,(result,said)
    steps=[v for r,v,*_ in tx['w'] if r==0x36]
    assert len(steps)==1+18+72+1
    assert set(steps)=={0x22,0x1a,0x12,0x0a}
    assert steps[1:19]==[0x22,0x1a,0x22,0x12,0x22,0x0a]*3
    assert steps[19:43]==[0x1a,0x22]*12
    assert steps[43:67]==[0x12,0x22]*12
    assert steps[67:91]==[0x0a,0x22]*12
    assert steps[-1]==0x22
    assert tx['log'][0][0]=='tx_on' and tx['log'][-1][0]=='tx_off'
    assert not any(x[0]=='tx_pa' and x[1] for x in tx['log'])
    assert tx['log'][-1][2]-tx['log'][0][2]<650000
    assert all(after.get(r,0)==BASE.get(r,0) for r in (0x3f,0x58,0x59,0x70,0x72))

@need_clang
def test_stock_host_rejects_gain_cal():
    tx={};model=Model(tx)
    result,said,after,writes=run(BASE,src=SOURCE,level=3,tx=tx,rx_hz=446000000,fsk=model)
    assert result==-3 and tx['log'][-1][0]=='tx_off'
    assert writes==[(0x36,0x22)]

@need_clang
def test_calibrator_rejects_wrong_hz():
    tx={}
    result,said,after,writes=run(BASE,src=SOURCE,level=3,tx=tx,rx_hz=146520000)
    assert result==-1 and not tx.get('log')

@need_clang
def test_v2_guarded_calibration_receiver_settling(monkeypatch):
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    tx={};model=Model(tx)
    source=str(ROOT/'c/k6/mod/ssb_exciter_complex_gain_cal_v2.c')
    result,said,after,writes=run(BASE,src=source,level=3,tx=tx,rx_hz=446000000,
                                  fsk=model,ticks_us=5,read_us=80,
                                  write_us=lambda reg,t:200 if reg==0x36 else 100)
    assert result==88,(result,said)
    steps=[v for r,v,*_ in tx['w'] if r==0x36]
    assert len(steps)==1+18+36+1
    assert steps[1:19]==[0x22,0x1a,0x22,0x12,0x22,0x0a]*3
    assert steps[19:31]==[0x1a,0x22]*6
    assert steps[31:43]==[0x12,0x22]*6
    assert steps[43:55]==[0x0a,0x22]*6
    assert steps[-1]==0x22
    assert not any(x[0]=='tx_pa' and x[1] for x in tx['log'])
    assert tx['log'][-1][0]=='tx_off'
    elapsed=tx['log'][-1][2]-tx['log'][0][2]
    print('V2 TX elapsed us',elapsed)
    assert 465000<elapsed<610000

@need_clang
def test_v2_stock_rejected():
    tx={};model=Model(tx)
    source=str(ROOT/'c/k6/mod/ssb_exciter_complex_gain_cal_v2.c')
    ret,said,after,writes=run(BASE,src=source,level=3,tx=tx,rx_hz=446000000,fsk=model)
    assert ret==-3 and writes==[(0x36,0x22)] and tx['log'][-1][0]=='tx_off'
