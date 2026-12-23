import sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/upstream_ssb'))
import mini_fmssb_model as m
CAL={'pos':[[0,0],[1,100],[2,200]]}
MAP={'codes':['D7','D7','C4','C3','C2'],'level_db':{'120':[0,-1,-26,-36,None]}}
D={'FS_RATE':1000,'FS_DIAL_HZ':0,'FS_ENV_DIV':2,'FS_PA':120,'FS_ENVG':1}
def test_gain_levels_and_update_slots():
    seq=np.array([0,1,2,1,2]);env=np.array([0xd7,0xc4,0xc3]);z,fs=m.model(CAL,seq,env,D,None,80,up=10,gain_map=MAP)
    assert fs==10000 and len(z)==50
    assert np.allclose(abs(z),np.repeat([1,10**(-26/20),10**(-36/20)],[20,20,10]))
    assert np.array_equal(m.realized(seq,D,env),[0,1,1,1,1])
def test_unmeasured_code_refused():
    with pytest.raises(ValueError,match='unmeasured'):m.model(CAL,[0,1],[0xc2],D,None,80,gain_map=MAP)
def test_missing_map_and_wrong_length_refused():
    with pytest.raises(ValueError,match='gain-code map'):m.model(CAL,[0,1],[0xd7],D,None,80)
    with pytest.raises(ValueError,match='schedule'):m.model(CAL,[0,1,2],[0xd7],D,None,80,gain_map=MAP)
def test_settling_is_explicit():
    z,_=m.model(CAL,[0,1],[0xd7],D,None,80,up=10,gain_map=MAP,gain_hz=100)
    assert 0<abs(z[0])<abs(z[-1])<1
