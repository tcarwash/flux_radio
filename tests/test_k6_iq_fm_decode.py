"""Synthetic IQ-only test: no serial, PTT, RF, or physical radio."""
import json
import math
import sys
import wave
from pathlib import Path

import numpy as np
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import k6_iq_fm_decode as fm


def fixture(tmp_path, *, rate=20000., hz=680., dev=1750., duration=.5):
    n = int(rate * duration)
    t = np.arange(n) / rate
    freq = 850 + dev * np.sin(2 * np.pi * hz * t)
    phase = np.cumsum(2 * np.pi * freq / rate)
    z = (87 * np.exp(1j * phase))
    components = np.clip(np.rint(np.stack((z.real,z.imag), axis=1)), -128, 127).astype(np.int8)
    lengths = [100] * (n//100)
    if n%100: lengths.append(n%100)
    frames = []
    observed = 0
    for i,k in enumerate(lengths):
        observed += k
        frames.append((i,(observed-k)*64*4,int(observed/rate*96e6),int(96e6/rate/64/4*256),k,1,4))
    npz = tmp_path/'sample.npz'
    np.savez_compressed(npz, samples=components.reshape(-1),frames=np.asarray(frames,dtype=np.uint32))
    report={'passed':True,'output_samples_per_second':rate,
            'continuity':dict(sequence_gaps=0,index_gaps=0,nonmonotonic_timestamps=0,
                              frame_count_mismatch=0,missing_samples=0),
            'stats':dict(outputs=n,frames=len(frames),status=0,mode=1,ratio=4,
                         overruns=0,uncertain=0,tx_drops=0,dma_errors=0)}
    report_file=tmp_path/'sample.json'
    report_file.write_text(json.dumps(report))
    return npz,report_file,report


def test_synthetic_nfm_roundtrip_and_wav(tmp_path):
    npz, metadata,_ = fixture(tmp_path)
    sample,fs,report = fm.load_verified(npz,metadata)
    assert sample.shape==(10000,2) and fs==20000
    iq=sample[:,0]+1j*sample[:,1]
    wav,info=fm.demodulate_nfm(iq,fs,deviation_hz=2500,deemphasis_us=0)
    assert wav.dtype==np.dtype('<i2') and len(wav)>=3950
    fft = np.abs(np.fft.rfft(wav.astype(float)*np.hanning(len(wav))))
    freqs=np.fft.rfftfreq(len(wav),d=1/8000)
    peak=float(freqs[np.argmax(fft[5:])+5])
    assert abs(peak - 680)<8
    assert 750 < info['center_offset_hz'] < 950
    assert info['clipping_fraction']==0
    result=fm.process(npz,metadata,tmp_path/'audio.wav')
    assert result['qualified_audio'] is False
    with wave.open(str(tmp_path/'audio.wav'),'rb') as file:
        assert file.getnchannels()==1 and file.getsampwidth()==2 and file.getframerate()==8000
        assert file.getnframes()>=3950
    with pytest.raises(FileExistsError):
        fm.process(npz,metadata,tmp_path/'audio.wav')


@pytest.mark.parametrize('corruption', [
    lambda x: x.update(passed=False),
    lambda x: x['continuity'].update(missing_samples=1),
    lambda x: x['continuity'].pop('index_gaps'),
    lambda x: x['stats'].update(mode=0),
    lambda x: x['stats'].update(overruns=2),
    lambda x: x.update(output_samples_per_second=0),
    lambda x: x['stats'].update(outputs=7),
])
def test_reject_failed_or_undocumented_capture(tmp_path, corruption):
    npz,metadata,r = fixture(tmp_path)
    corruption(r)
    metadata.write_text(json.dumps(r))
    with pytest.raises(ValueError):
        fm.load_verified(npz,metadata)
    assert not (tmp_path/'audio.wav').exists()


def test_refuse_frame_metadata_mismatch(tmp_path):
    npz,metadata,_=fixture(tmp_path)
    with np.load(npz) as f:
        samples=f['samples']; frames=f['frames']
    frames[1,1]+=128
    np.savez_compressed(npz, samples=samples,frames=frames)
    with pytest.raises(ValueError,match='source indices'):
        fm.load_verified(npz,metadata)


def test_reject_zero_signal_and_bad_deviation():
    iq=np.zeros(1000,dtype=np.complex64)
    with pytest.raises(ValueError,match='amplitude'):
        fm.demodulate_nfm(iq,20000)
    iq=np.ones(1000,dtype=np.complex64)
    with pytest.raises(ValueError,match='invalid measured'):
        fm.demodulate_nfm(iq,20000,deviation_hz=11000)
    with pytest.raises(ValueError):
        fm.demodulate_nfm(iq,0)
