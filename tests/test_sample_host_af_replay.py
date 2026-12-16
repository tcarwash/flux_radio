"""USB receive-audio service replay, no radio I/O or private WAV copying."""
from pathlib import Path
import hashlib
import subprocess
import sys
import wave

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from sample_host_af_replay import run

def test_synthetic_host_usb_audio(tmp_path):
    p=tmp_path/"test.wav"
    t=np.arange(48000)/48000
    samples=np.rint(np.sin(2*np.pi*1200*t)*10000).astype("<i2")
    with wave.open(str(p),"wb") as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(48000)
        f.writeframes(samples.tobytes())
    report=run(p,hashlib.sha256(p.read_bytes()).hexdigest())
    assert report["delivered_frames"]==8000
    assert report["pcm_integrity"] and report["gap_frames"]==0
    assert report["serial_or_radio_access"] is False

@pytest.mark.parametrize("name,hash256",[
    ("aioc2-quiet-12s.wav","23e68cb630b2268393571c9ed29eb05b3170ada5225002fa5f81ff611655467c"),
    ("aioc2-noaa-162550-mon-20s.wav","1cc1e0cf0a57a76cd678d61f0e2148c81d9fd067ccb4b9f7479d2aa9080ef6f0")
])
def test_uv21_historical_physical_usb_capture(name,hash256):
    directory=Path.home()/"radio-backups/uv21-pro-v4/flux-aioc2-physical-check-20261211"
    wav=directory/name
    if not wav.is_file():
        pytest.skip("historical local recording not present")
    report=run(wav,hash256)
    assert report["pcm_integrity"] and report["gap_frames"]==0
    assert report["delivered_frames"]>90000
    assert report["serial_or_radio_access"] is False

def test_missing_or_wrong_archive_hash(tmp_path):
    p=tmp_path/"a.wav"
    with wave.open(str(p),"wb") as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(48000)
        f.writeframes(b"\0\0"*4800)
    with pytest.raises(ValueError,match="SHA-256"):
        run(p,"0"*64)
