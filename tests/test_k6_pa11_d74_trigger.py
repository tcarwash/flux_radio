"""TH-D74-triggered receive-audio test guards; no radio connected."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from k6_pa11_d74_trigger import tone_profile, ready, next_squelch_rise

def fm_signal(freq,fs=17504.0,n=1024,amplitude=220):
    t=np.arange(n)/fs
    return 5541+amplitude*np.sin(2*np.pi*freq*t)


@pytest.mark.parametrize("frequency,expected",[(1200,"mark_1200"),(2200,"space_2200")])
def test_identifies_bell202_tone(frequency,expected):
    result=tone_profile(fm_signal(frequency),17504)
    assert abs(result[expected]["peak_frequency_hz"]-frequency)<20
    assert result[expected]["peak_to_highband_noise_db"]>35
    assert result["samples"]==1024


def test_quiet_baseline_has_low_rms():
    quiet=np.full(1024,5541,dtype=np.float64)
    result=tone_profile(quiet,17504)
    assert result["rms_counts"]<.1


def state(**overrides):
    current=dict(transmitting=False,standby_idle=True,sleeping=False,
        master=0,squelch_open=False,vfos=[{"hz":144390000,"mode":"FM"}])
    current.update(overrides)
    return current


def test_no_tx_or_wrong_frequency_accepted():
    ready(state(),144390000)
    with pytest.raises(RuntimeError):
        ready(state(transmitting=True),144390000)
    with pytest.raises(RuntimeError):
        ready(state(standby_idle=False),144390000)
    with pytest.raises(RuntimeError):
        ready(state(sleeping=True),144390000)
    with pytest.raises(RuntimeError):
        ready(state(),146560000)


def test_squelch_rising_edge_only(monkeypatch):
    import k6_pa11_d74_trigger as trigger
    class Fake:
        def __init__(self,vals):
            self.values=iter(vals)
        def status(self):
            return state(squelch_open=next(self.values))
    radio=Fake([True,True,False,False,True])
    monkeypatch.setattr(trigger.time,"sleep",lambda _:None)
    observed=next_squelch_rise(radio,trigger.time.monotonic()+1,.025)
    assert observed["squelch_open"]


def test_rejects_tx_during_monitoring(monkeypatch):
    import k6_pa11_d74_trigger as trigger
    class Fake:
        def __init__(self):
            self.calls=0
        def status(self):
            self.calls+=1
            return state(transmitting=self.calls>1)
    monkeypatch.setattr(trigger.time,"sleep",lambda _:None)
    with pytest.raises(RuntimeError,match="TX detected"):
        next_squelch_rise(Fake(),trigger.time.monotonic()+1,.025)
