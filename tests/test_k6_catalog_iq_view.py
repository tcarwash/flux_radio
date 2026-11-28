"""Verified offline IQ waterfall and FM preview; deliberately no radio contact."""
from __future__ import annotations

import base64
import io
import json
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import k6_iq_view as view
import k6_store


def make_capture(folder, *, corrupt=None):
    sample_rate=20000
    n=10000
    t=np.arange(n)/sample_rate
    hz=850 + 300 * np.sin(2 * np.pi * 680 * t)
    z=87 * np.exp(1j*np.cumsum(2*np.pi*hz/sample_rate))
    iq=np.clip(np.rint(np.stack((z.real,z.imag),axis=1)), -127,127).astype(np.int8)
    parts=[]
    for i in range(0,n,100):
        parts.append((i//100,i*64*4,int((i+100)/sample_rate*96e6),int(96e6/sample_rate/64/4*256),100,1,4))
    npz=folder/'capture.npz';report=folder/'capture.json'
    np.savez_compressed(npz,samples=iq.reshape(-1),frames=np.asarray(parts,dtype=np.uint32))
    metadata={'passed':True,'output_samples_per_second':sample_rate,
              'continuity':{'sequence_gaps':0,'index_gaps':0,'nonmonotonic_timestamps':0,
                            'frame_count_mismatch':0,'missing_samples':0},
              'stats':{'outputs':n,'frames':len(parts),'mode':1,'ratio':4,'overruns':0,
                       'uncertain':0,'dma_errors':0,'tx_drops':0,'status':0}}
    if corrupt: corrupt(metadata)
    report.write_text(json.dumps(metadata))
    return npz,report


def test_spectrum_waterfall_and_audio_are_derived_from_validated_samples(tmp_path):
    npz,report=make_capture(tmp_path)
    result=view.analyze(npz,report)
    assert result['kind']=='verified_offline_iq_view'
    assert result['qualified_rf'] is False and result['qualified_audio'] is False
    assert len(result['spectrum'])==128 and 1<=len(result['waterfall'])<=48
    assert all(len(row)==128 for row in result['waterfall'])
    assert len(result['waterfall_row_times_s_approx'])==len(result['waterfall'])
    assert all(b>a for a,b in zip(result['waterfall_row_times_s_approx'],result['waterfall_row_times_s_approx'][1:]))
    assert abs(result['peak_offset_hz_approx']-850) < 100
    assert result['capture_checks']['missing_samples']==0
    assert result['capture_checks']['clips']==0
    assert result['fm']['qualified_audio'] is False
    data=base64.b64decode(result['audio_wav_base64'])
    with wave.open(io.BytesIO(data),'rb') as audio:
        assert audio.getnchannels()==1 and audio.getframerate()==8000
        assert audio.getnframes()>3950
    nofm=view.analyze(npz,report,fm=False)
    assert 'audio_wav_base64' not in nofm and 'fm' not in nofm


def test_empty_iq_is_not_misrepresented_as_measured_carrier(tmp_path):
    npz,report=make_capture(tmp_path)
    with np.load(npz) as archive:
        frames=archive['frames']
        samples=np.zeros_like(archive['samples'])
    np.savez_compressed(npz,frames=frames,samples=samples)
    out=view.analyze(npz,report,fm=False)
    assert out['peak_offset_hz_approx'] is None
    assert out['qualified_rf'] is False
    assert max(out['spectrum'])<=-110
    with pytest.raises(ValueError,match='amplitude'):
        view.analyze(npz,report,fm=True)


def test_reject_missing_samples_and_unverified_status(tmp_path):
    npz,report=make_capture(tmp_path,corrupt=lambda d:d['continuity'].update(missing_samples=5))
    with pytest.raises(ValueError,match='continuity'):
        view.analyze(npz,report)
    npz,report=make_capture(tmp_path,corrupt=lambda d:d.update(passed=False))
    with pytest.raises(ValueError,match='not verified'):
        view.analyze(npz,report)


@pytest.fixture
def catalog(tmp_path):
    app=k6_store.create_app(k6_store.ModuleStore(config=tmp_path/'catalog.json'))
    client=app.test_client()
    client.get('/control')
    with client.session_transaction() as sess: token=sess['live_radio_token']
    npz,report=make_capture(tmp_path)
    return app,client,token,npz,report


def submit(client,token,npz,report,*,fm='yes',host=None):
    request={'data':{'token':token,'fm':fm,
                     'capture':(io.BytesIO(npz.read_bytes()),'capture.npz'),
                     'report':(io.BytesIO(report.read_bytes()),'capture.json')},
             'content_type':'multipart/form-data'}
    if host: request['headers']={'Host':host}
    return client.post('/control/iq/analyze',**request)


def test_browser_analysis_works_without_selected_serial_port(catalog):
    app,client,token,npz,report=catalog
    page=client.get('/control')
    assert b'id="iq-offline-panel"' in page.data
    assert b'id="iq-analyze-form"' in page.data
    assert b'iq-view.js' in page.data
    assert b'No radio access' in page.data or b'no radio access' in page.data
    result=submit(client,token,npz,report)
    assert result.status_code==200
    assert result.json['qualified_audio'] is False
    assert len(result.json['waterfall'])==19
    assert result.headers['Cache-Control'] == 'no-store'
    assert submit(client,token,npz,report,fm='no').status_code==200


def test_browser_rejects_unauthorized_and_partial_uploads(catalog):
    _,client,token,npz,report=catalog
    assert submit(client,'invalid',npz,report).status_code==403
    assert submit(client,token,npz,report,host='untrusted.example').status_code==403
    response=client.post('/control/iq/analyze',data={'token':token},content_type='multipart/form-data')
    assert response.status_code==400
    assert submit(client,token,npz,report).status_code==200
    broken=report.parent/'broken.json'
    corrupt=json.loads(report.read_text());corrupt['continuity']['index_gaps']=1
    broken.write_text(json.dumps(corrupt))
    rejected=submit(client,token,npz,broken)
    assert rejected.status_code==400 and 'continuity' in rejected.json['error']
    assert client.post('/control/iq/analyze',data={'token':token,'capture':(io.BytesIO(b'BAD'),'payload.npz'),
                  'report':(io.BytesIO(report.read_bytes()),'report.json')},
                  content_type='multipart/form-data').status_code==400


def test_iq_is_disabled_remotely_and_never_opens_serial(monkeypatch,catalog):
    _,client,token,npz,report=catalog
    import serial
    monkeypatch.setattr(serial,'Serial',lambda *a,**kw:(_ for _ in ()).throw(AssertionError('radio touched')))
    assert submit(client,token,npz,report).status_code==200
    response=client.post('/control/iq/analyze',data={'token':token},
               environ_overrides={'REMOTE_ADDR':'198.51.100.9'})
    assert response.status_code==403
