import sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from ssb_held_plateaus import measure

def test_known_steps():
    fs=1024000;t=np.arange(fs//2)/fs
    f=np.where(t<.15,-281228,np.where(t<.30,-280128,-281228))
    rng=np.random.default_rng(1)
    z=np.exp(2j*np.pi*np.cumsum(f)/fs)+.01*(rng.normal(size=len(t))+1j*rng.normal(size=len(t)))
    r=measure(z,fs,-281000,[["carrier",.04,.12],["step",.19,.27],["return",.34,.42]])
    assert abs(r[1]["relative_hz"]-1100)<2
    assert abs(r[2]["relative_hz"])<2
    assert abs(r[1]["relative_amplitude_db"])<.1

def test_invalid_windows():
    with pytest.raises(ValueError):measure(np.ones(10000,dtype=complex),32000,0,[["step",0,.1]])
