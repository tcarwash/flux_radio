"""Synthetic IQ VREG pulse regression under 20-40Hz LO offsets."""
from pathlib import Path
import sys
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from ssb_vreg_single_analysis import estimate_binned,bin_signal,RATE

@pytest.mark.parametrize('gain_db,phase_deg',[(-.5,3.),(-1.0,-2.),(1.5,5.)])
@pytest.mark.parametrize('freq_hz',[-25.,20.,37.])
def test_one_pulse_amplitude_and_phase(gain_db,phase_deg,freq_hz):
    t=np.arange(round(1.03*RATE))/RATE
    # tiny time-varying drift and asymmetric edges
    time_start=.725
    time_end=.751
    state=((t>time_start)&(t<time_end))
    amp=(.015*10**((gain_db*state+.8*(t-.74))/20)).astype(float)
    ph=2*np.pi*freq_hz*t+2*np.pi*4*(t-.74)**2+state*np.deg2rad(phase_deg)
    y=amp*np.exp(1j*ph)
    bins=bin_signal(y)
    a=estimate_binned(*bins,edge_range=(.719,.730),width_range=(.022,.03))
    assert abs(a['fit_first_edge_s']-time_start)<.003
    assert abs(a['fit_second_edge_s']-time_end)<.003
    assert abs(a['relative_amplitude_db']-gain_db)<.20,(a,gain_db)
    assert abs(a['phase_shift_deg']-phase_deg)<3.2,(a,phase_deg)
