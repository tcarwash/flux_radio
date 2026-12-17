"""Synthetic offline IQ stage alignment and complex calibration recovery."""
import sys
from pathlib import Path
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from ssb_complex_gain_analysis import FS,RATE,PLATEAU,DYNAMIC_V2,LEVEL_DB,analyze

@pytest.mark.parametrize("carrier_hz",[8,25,-25])
def test_v2_align_and_complex_gain_from_synthetic(carrier_hz):
    from scipy.signal import resample_poly
    rng=np.random.default_rng(5)
    stage_start=.683
    step1=.0115
    step2=.0027
    num=int(1.28*FS)
    t=np.arange(num)/FS
    gain=np.ones(num,float)
    ph=np.zeros(num,float)
    alevels={0x22:1.,0x1a:10**(-.6375/20),0x12:10**(-3.4046/20),0x0a:10**(-11.1363/20)}
    angles={0x22:0,0x1a:np.radians(-3),0x12:np.radians(5),0x0a:np.radians(-8)}
    t0=stage_start
    for c in PLATEAU:
        mask=(t>=t0)&(t<t0+step1)
        gain[mask]=alevels[c];ph[mask]=angles[c]
        t0+=step1
    for c in DYNAMIC_V2:
        mask=(t>=t0)&(t<t0+step2)
        gain[mask]=alevels[c];ph[mask]=angles[c]
        t0+=step2
    z=(.014*gain*np.exp(1j*(2*np.pi*carrier_hz*t+ph))).astype('complex64')
    # Analyzer translates from a real RTL spectrum around -281200Hz.
    z=z*np.exp(-2j*np.pi*281200*t)
    d=analyze(z,round(.56*FS),version=2)
    # Plateau centers are identifiable from the waveform; the exact
    # register edge is not, because entire windows within one flat
    # plateau can score equally well. Require <one half-plateau.
    assert abs(d['stage1']['start_s']-stage_start)<.0058,d['stage1']
    assert abs(d['stage1']['step_period_s']-step1)<.0002
    assert d['stage1']['rms_fit_error_db']<.4
    assert abs(d['stage2']['step_period_s']-step2)<.0002
    for c,phdeg in [('0x1a',-3),('0x12',5),('0x0a',-8)]:
        r=d['complex_gain']['by_code'][c]
        assert abs(r['relative_phase_deg']['mean']-phdeg)<2.,(c,r)
    for c,db in [('0x1a',-.6375),('0x12',-3.4046),('0x0a',-11.1363)]:
        r=d['complex_gain']['by_code'][c]
        assert abs(r['relative_db']['mean']-db)<.35,(c,r)


def test_refuse_contaminated_v1_capture():
    from ssb_complex_gain_analysis import analyze
    with pytest.raises(ValueError,match='unsettled RTL gain'):
        analyze(np.zeros(1024,dtype=np.complex64),round(.5*FS),version=1)
