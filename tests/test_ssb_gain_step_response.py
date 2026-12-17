"""Pure offline test of inference against synthetic dynamic PA-off gain."""
from pathlib import Path
import sys
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import ssb_gain_step_response as m
from ssb_complex_gain_analysis import DYNAMIC_V2

def test_crossing_interpolates_both_edges():
    x=np.array([0.,1.,2.,3.]);y=np.array([1.,.5,0.,.5])
    assert abs(m.crossing(x,y,.75,0,2,'down')-.5)<1e-8
    assert abs(m.crossing(x,y,.25,2,3,'up')-2.5)<1e-8
    assert m.crossing(x,y,2,0,3,'down') is None

def test_group_and_summary_known_synthetic_gain(monkeypatch):
    rate=m.RATE;fit={'start_s':.9156,'step_period_s':.00275}
    t=np.arange(round(1.08*rate))/rate
    low_ratios={0x22:1.0,0x1a:.91,0x12:.68,0x0a:.27}
    target=np.ones(len(t))
    for j,code in enumerate(DYNAMIC_V2):
        a=round((fit['start_s']+j*fit['step_period_s'])*rate)
        b=round((fit['start_s']+(j+1)*fit['step_period_s'])*rate)
        target[a:b]=low_ratios[code]
    state=1.
    gain=np.empty(len(t))
    for j,v in enumerate(target):
        tau=.00055 if v<state else .00035
        state+=(1-np.exp(-1/rate/tau))*(v-state)
        gain[j]=state
    y=gain*np.exp(2j*np.pi*22*t)
    monkeypatch.setattr(m,'resample_poly',lambda *a,**k:y)
    groups=m.group_responses(np.ones(5,dtype=np.complex64),fit)
    assert [len(groups[c]) for c in ('0x1a','0x12','0x0a')]==[5,6,6]
    out=m.summarize(groups)
    assert out['0x0a']['effective_low_db']<-8.0
    assert out['0x0a']['down_10to90_us'] is not None
    assert out['0x0a']['up_10to90_us'] is not None

def test_reject_wrong_cadence(monkeypatch):
    monkeypatch.setattr(m,'resample_poly',lambda *a,**k:np.ones(40000,dtype=np.complex64))
    with pytest.raises(ValueError):
        m.group_responses(np.ones(1,dtype=np.complex64),
            {'start_s':.916,'step_period_s':.0005})
