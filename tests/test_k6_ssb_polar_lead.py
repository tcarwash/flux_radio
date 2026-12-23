"""Unqualified K6B phase/amplitude lead scheduler tests at instruction level."""
from pathlib import Path
import sys,json
import pytest
import test_k6_i2s as emu
from test_k6_i2s import need_clang,run
from test_k6_ssb_pilot import FSK_BASE
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from ssb_k6_polar_deep_seq import generate

def regs(tx):
    r=dict(FSK_BASE)
    r[0x30]=lambda _:0xc1fa if any(n=='tx_on' for n,*_ in tx.get('log',[])) and not any(n=='tx_off' for n,*_ in tx.get('log',[])) else 0xbff1
    return r

@pytest.mark.parametrize('mod,expected,amps',[
    ('ssb_fsk_polar_lead.c',84,{0x1a,0x12}),
    ('ssb_fsk_polar_deep_lead.c',85,{0x12,0x0a})
])
@need_clang
def test_early_gain_complete_before_fsk_phase(monkeypatch,mod,expected,amps):
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    tx={}
    source=str(ROOT/'c/k6/mod'/mod)
    ret,said,after,writes=run(regs(tx),src=source,level=3,tx=tx,rx_hz=446000000,
                              ticks_us=5,write_us=lambda r,t:120 if r==0x70 else 150 if r==0x36 else 120)
    assert ret==expected,(ret,said)
    phase=[t for r,v,t in tx['w'] if r==0x70][2:-1]
    amp=[(v,t) for r,v,t in tx['w'] if r==0x36]
    assert len(phase)==200 and len(amp)==102
    assert set(v for v,t in amp[1:])==amps
    assert abs((phase[-1]-phase[0])-199*500)<150
    assert max(b-a for a,b in zip(phase,phase[1:]))<650
    # Every 2ksps two-tone phase sample begins at its own absolute tick.
    # The low-power amplitude change for each changed slot precedes phase.
    tracked=[]
    last=0x22
    for i,period in enumerate(phase):
        if i==0:
            assert amp[1][1]<phase[0]
            last=amp[1][0]
        else:
            # At most one RF gain write per slot, all changes preceded phase.
            candidates=[x for x in amp[1:] if phase[i-1]<x[1]<period]
            assert len(candidates)<=1
            if candidates:last=candidates[0][0]
    assert not any(n=='tx_pa' and v for n,v,_ in tx['log'])
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]

@pytest.mark.parametrize('mod',('ssb_fsk_polar_lead.c','ssb_fsk_polar_deep_lead.c'))
@need_clang
def test_lead_overrun_aborts_and_dekeys(monkeypatch,mod):
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    tx={}
    ret,said,after,writes=run(regs(tx),src=str(ROOT/'c/k6/mod'/mod),
                           level=3,tx=tx,rx_hz=446000000,ticks_us=5,
                           write_us=lambda r,t:120 if r==0x70 else 510 if r==0x36 else 120)
    assert ret!=84 and ret!=85,(ret,said)
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]

@pytest.mark.parametrize('mod',('ssb_fsk_polar_lead.c','ssb_fsk_polar_deep_lead.c'))
@need_clang
def test_lead_module_denied_without_fast_host(mod):
    tx={}
    ret,said,after,writes=run(regs(tx),src=str(ROOT/'c/k6/mod'/mod),
                             level=3,tx=tx,rx_hz=446000000,ticks_us=5,write_us=120)
    assert ret==-10,(ret,said)
    assert tx['log'][-1][0]=='tx_off'

def test_deep_amp_quantizer_only_measured_codes():
    cal=json.loads((ROOT/'tools/upstream_ssb/data/k6b_paoff_amp_coarse.json').read_text())
    s,m=generate(cal)
    assert m['count']=={'0x12':100,'0xa':100} and m['transitions']==100
    assert len(s)==200

@pytest.mark.parametrize('mod,expected',[
    ('ssb_fsk_polar_lead.c',84),
    ('ssb_fsk_polar_deep_lead.c',85)
])
@need_clang
def test_lead_nontrivial_spi_read_latency(monkeypatch,mod,expected):
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    tx={}
    ret,said,after,writes=run(regs(tx),src=str(ROOT/'c/k6/mod'/mod),
                              level=3,tx=tx,rx_hz=446000000,ticks_us=5,
                              read_us=80,write_us=lambda r,t:120 if r==0x70 else 150 if r==0x36 else 120)
    assert ret==expected,(ret,said)
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]

@need_clang
def test_deep_200us_lead_realistic_register_cost(monkeypatch):
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    tx={}
    mod='ssb_fsk_polar_deep_lead200.c'
    count=[0]
    def write_cost(reg,t):
        if reg==0x70:return 120
        if reg==0x36:
            count[0]+=1
            return 200 if count[0]%16==0 else 110
        return 120
    ret,said,after,writes=run(regs(tx),src=str(ROOT/'c/k6/mod'/mod),
                              level=3,tx=tx,rx_hz=446000000,ticks_us=5,
                              read_us=80,write_us=write_cost)
    assert ret==86,(ret,said)
    steps=[t for r,v,t in tx['w'] if r==0x70][2:-1]
    assert len(steps)==200
    assert abs((steps[-1]-steps[0])-199*500)<150
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]
