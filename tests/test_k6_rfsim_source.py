import json
import numpy as np
from sim.k6emu.rf.sources import open_source

def test_rfsim_source_deterministic_and_contiguous(tmp_path):
    rate=48000; carrier=146_520_000.
    data=np.ones(4000,dtype=np.complex64)
    infile=tmp_path/'source.npy';np.save(infile,data)
    config=dict(source='npy:'+str(infile),profile='mobile-urban',duration_s=2,
                seed=12,snr_db=18)
    spec='rfsim:'+json.dumps(config)
    def acquire(split):
        s=open_source(spec,rate=rate,center_hz=carrier)
        try:
            return np.r_[s.read(2000),s.read(2000)] if split else s.read(4000)
        finally:s.close()
    whole=acquire(False)
    np.testing.assert_allclose(acquire(True),whole,rtol=2e-6,atol=1e-5)
    assert np.all(np.isfinite(whole))
    assert not np.allclose(whole,data)

def test_rfsim_static_exact(tmp_path):
    src=tmp_path/'s.npy';np.save(src,np.ones(512,dtype=np.complex64))
    cfg=json.dumps(dict(source='npy:'+str(src),profile='static',duration_s=1))
    s=open_source('rfsim:'+cfg,rate=48000,center_hz=146_520_000)
    try:np.testing.assert_array_equal(s.read(512),np.ones(512,dtype=np.complex64))
    finally:s.close()
