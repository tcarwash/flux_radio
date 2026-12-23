from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from ssb_vreg_next_analysis import analyze,WINDOWS

def test_gain_fit_and_phase_near_constant_for_synthetic_coherent_carrier(monkeypatch):
    import ssb_vreg_next_analysis as analysis
    rate=1000
    time=np.arange(700,825)/1000+.0005
    amp=-40.0+.3*(time-.77)
    p=.3+3*(time-.77)+5*(time-.77)**2
    mid=(time>=.753)&(time<.781)
    amp[mid]-=.94
    p[mid]-=np.deg2rad(6.6)
    monkeypatch.setattr(analysis,'downconvert',lambda x:x)
    monkeypatch.setattr(analysis,'bin_signal',
        lambda x,a,b:(time,amp,p))
    result=analyze(np.ones(1,dtype=np.complex64))
    assert -.96<result['slope_corrected_relative_db']<-.92
    assert -7<result['phase_deg_vs_quadratic_reference']<-6
    assert result['count_1ms_bins']==[18,18,17]

def test_refuse_short_capture(monkeypatch):
    import pytest,ssb_vreg_next_analysis as analysis
    monkeypatch.setattr(analysis,'downconvert',lambda x:x)
    monkeypatch.setattr(analysis,'bin_signal',lambda x,a,b:
        (np.arange(8)*.001+.7,np.zeros(8),np.zeros(8)))
    with pytest.raises(ValueError):analyze(np.ones(1,dtype=np.complex64))
