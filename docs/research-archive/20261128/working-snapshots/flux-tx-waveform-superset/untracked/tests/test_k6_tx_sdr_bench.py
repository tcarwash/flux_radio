"""Fail-closed guards for the physical RF SDR test harness."""
from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from k6_tx_sdr_bench import ready,once,BUILD_ID,DEFAULT_VFO_HZ

SAFE={"watching":0,"standby_idle":True,"transmitting":False,
      "sleeping":False,"vfos":[{"hz":DEFAULT_VFO_HZ,"memory":False},
                               {"hz":DEFAULT_VFO_HZ,"memory":False}]}
CAPS={"build_id":BUILD_ID,"module_api_max":26,"fsk_rx":True}

def test_known_image_awaiting_tx_ready():
    assert ready(SAFE,CAPS,26)
    assert ready(SAFE,CAPS,23)
    assert not ready(SAFE,CAPS,31)

@pytest.mark.parametrize("attr,value",[
    ("standby_idle",False),("transmitting",True),("sleeping",True),
    ("watching",None),
])
def test_state_failclosed(attr,value):
    assert not ready({**SAFE,attr:value},CAPS,26)

def test_caps_failclosed():
    for key,bad in (("build_id","unknown"),("fsk_rx",False),
                    ("module_api_max",2)):
        assert not ready(SAFE,{**CAPS,key:bad},26)
    assert not ready({**SAFE,"vfos":[{"hz":433500000,"memory":False},SAFE["vfos"][1]]},CAPS,26)

def test_not_armed_never_attempts_io(tmp_path):
    with pytest.raises(ValueError,match="explicit"):
        once(26,tmp_path/"should-not-exist",enabled=False)
    assert not list(tmp_path.iterdir())

def test_invalid_durations_or_slots_never_attempt_io(tmp_path):
    for slot,duration in ((26,7.0),(26,0.1),(24,4.0)):
        with pytest.raises(ValueError):
            once(slot,tmp_path/"none",seconds=duration,enabled=True)
    assert not list(tmp_path.iterdir())

def test_refuse_existing_artifact_pre_io(tmp_path):
    target=tmp_path/"existing"
    target.with_suffix(".json").write_text("{}")
    with pytest.raises(FileExistsError):
        once(26,target,enabled=True)
