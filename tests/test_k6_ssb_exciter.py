"""Offline Thumb instruction tests; the model is not an RF qualification."""
from pathlib import Path
import test_k6_i2s as emu
from test_k6_ssb_pilot import BASE
from test_k6_i2s import need_clang

ROOT=Path(__file__).resolve().parents[1]
SRC=str(ROOT/'c/k6/mod/ssb_exciter_ladder.c')
CODES=[0x22,0x1a,0x12,0x0a,0x02,0x0a,0x12,0x1a,0x22]

class Model:
    def __init__(self,tx):
        self.tx=tx
        self.value=0x22
        self.pa_off=False
    def key(self,name,us):
        self.value=0xb4a2 if name=='tx_on' else 0x22
    def read(self,r,us):
        if r==0x30:
            names=[n for n,*_ in self.tx.get('log',[])]
            return 0xc1fa if 'tx_on' in names and 'tx_off' not in names else 0xbff1
        if r==0x36:
            if any(n=='tx_pa' and a==0 for n,a,_ in self.tx.get('log',[])) and not self.pa_off:
                self.pa_off=True
                self.value=0x22
            return self.value
    def write(self,r,v,us):
        assert r==0x36 and self.pa_off and v in CODES
        self.value=v

@need_clang
def test_exciter_ladder(monkeypatch):
    tx={}
    # The isolated mock represents the new lab callback, not the shipping
    # denylist. The Rust policy separately exhausts all requested values.
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    model=Model(tx)
    ret,said,_,writes=emu.run(BASE,src=SRC,level=3,rx_hz=446000000,tx=tx,fsk=model,write_us=120)
    assert ret==78,(ret,said)
    assert writes==[(0x36,v) for v in CODES]
    assert [n for n,*_ in tx['log']]==['tx_on','tx_pa','tx_pa','tx_off']
    assert tx['log'][0][1]==650
    assert model.value==0x22

@need_clang
def test_exciter_production_denial():
    tx={};model=Model(tx)
    ret,_,_,writes=emu.run(BASE,src=SRC,level=3,rx_hz=446000000,tx=tx,fsk=model)
    assert ret==-3 and writes==[(0x36,0x22)]
    assert tx['log'][-1][0]=='tx_off'

@need_clang
def test_exciter_wrong_frequency_no_key():
    tx={}
    ret,_,_,writes=emu.run(BASE,src=SRC,level=3,rx_hz=146520000,tx=tx)
    assert ret==-1 and not writes and not tx.get('log')

REF_SRC=str(ROOT/'c/k6/mod/ssb_exciter_ref_ladder.c')
REF_CODES=[0x22,0x1a,0x22,0x12,0x22,0x0a,0x22,0x02,0x22,
           0x02,0x22,0x0a,0x22,0x12,0x22,0x1a,0x22]

@need_clang
def test_interleaved_exciter_ladder(monkeypatch):
    tx={}
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    model=Model(tx)
    ret,said,_,writes=emu.run(BASE,src=REF_SRC,level=3,rx_hz=446000000,
                              tx=tx,fsk=model,write_us=120)
    assert ret==79,(ret,said)
    assert writes==[(0x36,v) for v in REF_CODES]
    assert [n for n,*_ in tx['log']]==['tx_on','tx_pa','tx_pa','tx_off']
    assert tx['log'][0][1]==650
    assert model.value==0x22
    assert tx['log'][-1][2]-tx['log'][0][2]<600000

@need_clang
def test_interleaved_exciter_production_denial():
    tx={};model=Model(tx)
    ret,_,_,writes=emu.run(BASE,src=REF_SRC,level=3,rx_hz=446000000,tx=tx,fsk=model)
    assert ret==-3 and writes==[(0x36,0x22)]
    assert tx['log'][-1][0]=='tx_off'

@need_clang
def test_interleaved_exciter_wrong_frequency_no_key():
    tx={}
    ret,_,_,writes=emu.run(BASE,src=REF_SRC,level=3,rx_hz=146520000,tx=tx)
    assert ret==-1 and not writes and not tx.get('log')

LATENCY_SRC=str(ROOT/'c/k6/mod/ssb_exciter_write_latency.c')
LATENCY_CODES=[0x22,0x1a,0x22,0x12,0x22,0x0a,0x22,0x02,
               0x22,0x02,0x22,0x0a,0x22,0x12,0x22,0x1a]

@need_clang
def test_guarded_gain_latency_module(monkeypatch):
    tx={}
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    model=Model(tx)
    ret,said,_,writes=emu.run(BASE,src=LATENCY_SRC,level=3,rx_hz=446000000,
                             tx=tx,fsk=model,write_us=120,ticks_us=5)
    assert ret==81,(ret,said)
    assert writes==[(0x36,v) for v in LATENCY_CODES]
    assert any(s.startswith('G36 T=') for s in said),said
    assert tx['log'][0][1]==650
    assert [n for n,*_ in tx['log']]==['tx_on','tx_pa','tx_pa','tx_off']
    assert tx['log'][-1][2]-tx['log'][0][2]<600000

@need_clang
def test_guarded_gain_latency_production_denial():
    tx={};model=Model(tx)
    ret,said,_,writes=emu.run(BASE,src=LATENCY_SRC,level=3,rx_hz=446000000,tx=tx,fsk=model)
    assert ret==-3 and writes==[(0x36,0x22)]
    assert tx['log'][-1][0]=='tx_off'

FAST_PERIODIC_SRC=str(ROOT/'c/k6/mod/ssb_exciter_fast_periodic.c')
@need_clang
def test_fast_periodic_gain_module_writes_and_teardown(monkeypatch):
    tx={}
    monkeypatch.setattr(emu,'REFUSED',tuple(r for r in emu.REFUSED if r!=0x36))
    model=Model(tx)
    ret,said,_,writes=emu.run(BASE,src=FAST_PERIODIC_SRC,level=3,rx_hz=446000000,
                              tx=tx,fsk=model,write_us=120,ticks_us=5)
    assert ret==83,(ret,said)
    assert writes[0]==(0x36,0x22) and len(writes)==33
    assert writes[1:]==[(0x36,0x12 if i%2==0 else 0x22) for i in range(32)]
    assert any(s.startswith('G36 A=') for s in said)
    assert [n for n,*_ in tx['log']]==['tx_on','tx_pa','tx_pa','tx_off']
    assert tx['log'][-1][2]-tx['log'][0][2]<600000

@need_clang
def test_fast_periodic_rejected_by_shipping_host():
    tx={};model=Model(tx)
    ret,said,_,writes=emu.run(BASE,src=FAST_PERIODIC_SRC,level=3,rx_hz=446000000,tx=tx,fsk=model)
    assert ret==-3 and writes==[(0x36,0x22)]
    assert tx['log'][-1][0]=='tx_off'
