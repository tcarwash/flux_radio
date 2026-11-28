"""Native behavior and copy-only overlay guard for the experimental link probe."""
from pathlib import Path
import ctypes as C
import shutil
import subprocess
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_shared_resident_probe_overlay import apply

@pytest.fixture
def probe(tmp_path):
    if not shutil.which('cc'):pytest.skip('no host compiler')
    so=tmp_path/'probe.so'
    subprocess.run(['cc','-shared','-fPIC','-O2','-Wall','-Wextra','-Werror',
                    str(ROOT/'c/k6/mod/k6_shared_resident_probe.c'),'-o',str(so)],
                   check=True,capture_output=True)
    lib=C.CDLL(str(so))
    lib.k6_shared_probe_battery.argtypes=[C.c_uint]
    assert lib.k6_shared_probe_init()==0
    state=(C.c_uint8*976).in_dll(lib,'K6_SHARED_RESIDENT')
    return lib.k6_shared_probe_battery,state

def test_three_low_samples_and_one_notice_per_episode(probe):
    sample,state=probe
    assert [sample(0) for _ in range(5)]==[0,0,1,0,0]
    assert state[720:722]==[1,1]
    assert bytes(state[754:765])==b'LOW BATTERY'
    assert sample(4)==0
    assert [sample(0) for _ in range(3)]==[0,0,1]
    assert state[720:722]==[2,2]

def test_single_dip_and_invalid_bars(probe):
    sample,state=probe
    assert [sample(x) for x in [0,0,1,0,4,5]]==[0,0,0,0,0,-1]
    assert state[720:722]==[0,0]

def test_overlay_refuses_normal_generated_path(tmp_path):
    with pytest.raises(ValueError,match='separate copied'):
        apply(tmp_path/'aura-fd6818b-port')
