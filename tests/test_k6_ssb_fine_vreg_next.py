"""Isolated REG36 secondary field RF test; emulation is not physical qualification."""
from pathlib import Path
import sys
import pytest
import test_k6_i2s as emu
from test_k6_i2s import need_clang
from test_k6_ssb_pilot import BASE
from test_k6_ssb_exciter import Model
ROOT=Path(__file__).resolve().parents[1]
SOURCE=str(ROOT/'c/k6/mod/ssb_fine_vreg_next_probe.c')
sys.path.insert(0,str(ROOT/'firmware/k6-aura'))
from importlib.machinery import SourceFileLoader
policy=SourceFileLoader('fine_vreg_next_overlay',str(ROOT/'firmware/k6-aura/apply-ssb-fine-vreg-next-bench.py')).load_module()
BENCH=ROOT/'firmware/k6-aura/ssb-exciter-policy.rs'
FINE=ROOT/'firmware/k6-aura/ssb-fine-vreg-next-policy.rs'

class GainModel(Model):
    def write(self,r,v,us):
        assert r==0x36 and self.pa_off and v in (0x22,0x12,0x11)
        self.value=v

@need_clang
def test_only_known_ref_and_one_vreg_candidate(monkeypatch):
    monkeypatch.setattr(emu,'REFUSED',tuple(v for v in emu.REFUSED if v!=0x36))
    tx={};model=GainModel(tx)
    ret,said,after,writes=emu.run(BASE,src=SOURCE,level=3,rx_hz=446000000,tx=tx,
                                  fsk=model,write_us=220,read_us=80,ticks_us=5)
    assert ret==90,(ret,said)
    assert writes==[(0x36,v) for v in [0x22,0x12,0x11,0x12,0x22,0x22]]
    assert not any(n=='tx_pa' and v for n,v,_ in tx['log'])
    assert [n for n,_,_ in tx['log']]==['tx_on','tx_pa','tx_pa','tx_off']
    assert tx['log'][0][1]==650
    assert tx['log'][-1][2]-tx['log'][0][2]<590_000
    assert model.value==0x22

@need_clang
def test_stock_denies_secondary_vreg():
    tx={};model=Model(tx)
    ret,said,after,writes=emu.run(BASE,src=SOURCE,level=3,rx_hz=446000000,
                                  tx=tx,fsk=model)
    assert ret==-3 and writes==[(0x36,0x22)]
    assert tx['log'][-1][0]=='tx_off'

@need_clang
def test_wrong_frequency_avoids_tx():
    tx={}
    ret,said,after,writes=emu.run(BASE,src=SOURCE,level=3,rx_hz=146520000,tx=tx)
    assert ret==-1 and not writes and not tx.get('log')

def test_isolated_policy_change_not_production(monkeypatch):
    q=BENCH.read_text();fine=FINE.read_text()
    assert policy.apply_policy(q,fine)==fine
    assert 'matches!(value, 0x22 | 0x12 | 0x11)' not in q
    assert 'matches!(value, 0x22 | 0x12 | 0x11)' in fine
    assert 'matches!(value, 0x22 | 0x1a | 0x12 | 0x0a | 0x02)' in q
    with pytest.raises(ValueError):
        policy.apply_policy(fine,fine)
    assert 'K6_SSB_FINE_VREG_NEXT_BENCH=1' in (ROOT/'tools/k6_build_ssb_fine_vreg_next_lab.sh').read_text()
