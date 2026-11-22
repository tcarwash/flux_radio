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

def test_long_8bit_pa11_pcm_decodes_only_crc_valid_synthetic_packet():
    from modem import aprs
    frame=aprs.frame("AG7SU-7","APRS",">Long K6 PA11 packet bench")
    afsk,_=aprs.packet_audio([frame],fs=8000,pre_flags=24)
    audio=np.rint(np.clip(170+55*afsk,0,253)).astype(np.uint8)
    # 8,192 samples at 8 kHz represent a long continuous K6 recording.
    audio=np.pad(audio,(200,8192-len(audio)-200),constant_values=170)
    report=tone_profile(audio,8000)
    assert report["samples"]==8192
    assert report["capture_seconds"]==pytest.approx(1.024)
    assert report["crc_valid_ax25_frames"]==1
    assert report["max_hdlc_flags"]>=5
    assert report["frames"][0]["ax25"]=="AG7SU-7>APRS:>Long K6 PA11 packet bench"
    assert report["frames"][0]["decoder"] in ("PLL","symbol-clock-sweep","adaptive-clock")
