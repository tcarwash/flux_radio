"""Offline regression tests for one-shot 70-cm RF capture and safe CAT restoration."""
from pathlib import Path
import json
import sys

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import k6_sdr_ptt_70cm as tx
import k6_70cm_live_rx_survey as rx


def synthetic_iq(*,carrier=False,fs=1_024_000,seconds=1.2):
    n=int(fs*seconds)
    rng=np.random.default_rng(123)
    re=rng.normal(0,1,n).astype(np.float32)
    im=rng.normal(0,1,n).astype(np.float32)
    if carrier:
        start,end=int(.24*fs),int(.54*fs)
        t=np.arange(end-start,dtype=np.float64)
        angle=2*np.pi*(-280_375)*t/fs
        re[start:end]+=25*np.cos(angle)
        im[start:end]+=25*np.sin(angle)
    data=np.empty(n*2,dtype=np.uint8)
    data[::2]=np.clip(np.rint(re+127.5),0,255).astype(np.uint8)
    data[1::2]=np.clip(np.rint(im+127.5),0,255).astype(np.uint8)
    return data


def test_background_baseline_not_occupied():
    assert tx.baseline_clear(synthetic_iq())<12


def test_70cm_detection_and_json_serialization():
    raw=synthetic_iq(carrier=True)
    data=tx.burst_analysis(raw,1_024_000)
    json.dumps(data)
    assert data["detected_rf_burst"] is True
    assert abs(data["carrier_offset_from_sdr_hz"]+280375)<500
    assert len(data["segments"])>=1
    assert abs(data["segments"][0]["duration_s"]-.3)<.04
    assert data["peak_bin_rise_db"]>15
    assert data["sdr_adc_clip_fraction"]==0


class FakeLink:
    def __init__(self,fail_on=None):
        self.hz=146_560_000
        self.calls=[]
        self.fail_on=fail_on
    def status(self):
        return {
            "master":0,"transmitting":False,"standby_idle":True,
            "sleeping":False,"vfos":[{"hz":self.hz,"memory":False,"mode":"FM"}],
            "rssi_dbm":-100,"squelch_open":False
        }
    def tune(self,hz):
        self.calls.append(hz)
        if hz==self.fail_on:raise RuntimeError("induced tune failure")
        self.hz=hz
        return self.status()


def test_scan_rx_only_restores_and_does_not_touch_flash(monkeypatch):
    monkeypatch.setattr(rx.time,"sleep",lambda _:None)
    link=FakeLink()
    result=rx.scan(link,frequencies=(433_500_000,446_150_000),samples=2,settle=0)
    assert result["error"] is None
    assert result["rx_only"]
    assert len(result["frequency_results"])==2
    assert link.calls==[433_500_000,446_150_000,146_560_000]
    assert result["restored_status"]["vfos"][0]["hz"]==146_560_000


def test_rx_restore_occurs_after_tune_failure(monkeypatch):
    monkeypatch.setattr(rx.time,"sleep",lambda _:None)
    link=FakeLink(fail_on=446_150_000)
    result=rx.scan(link,frequencies=(433_500_000,446_150_000),samples=1,settle=0)
    assert "induced tune failure" in result["error"]
    assert link.hz==146_560_000
    assert link.calls[-1]==146_560_000
