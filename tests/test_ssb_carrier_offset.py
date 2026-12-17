import sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from ssb_carrier_offset import estimate,correct

def test_relative_offset():
 fs=1024000;lo=446250000;nom=446000000;off=-31234.5;t=np.arange(fs)/fs;rng=np.random.default_rng(42)
 z=.03*(rng.normal(size=len(t))+1j*rng.normal(size=len(t)));k=(t>.4)&(t<.65);z[k]+=np.exp(2j*np.pi*(nom-lo+off)*t[k]);d=estimate(z,fs,lo,nom)
 assert abs(d['offset_hz']-off)<2 and d['frequency_p95_p5_hz']<3
 y=correct(z,fs,d['offset_hz']);f=np.angle(np.vdot(y[450000:550000],y[450001:550001]))*fs/(2*np.pi)
 assert abs(f-(nom-lo))<3

def test_no_carrier_refuses():
 rng=np.random.default_rng(2);z=rng.normal(size=400000)+1j*rng.normal(size=400000)
 with pytest.raises(ValueError,match='persistent'):estimate(z,1024000,446250000,446000000)
