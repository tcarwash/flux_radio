"""Local IQ jobs: explicit consent, exclusive cable handoff, uncertain recovery.

All tests inject capture runners; no physical serial, RF, PTT or firmware writes.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
sys.path.insert(0,str(ROOT/'tests'))
import k6_store
from k6_iq_jobs import IQCaptureJobs
from test_k6_catalog_iq_view import make_capture


def wait_phase(jobs, owner, job_id, phase, timeout=3):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        j=jobs.snapshot(owner,job_id)
        if j['phase']==phase:return j
        time.sleep(.01)
    raise AssertionError(f'IQ job did not reach {phase}: {j}')


def test_short_single_owner_job_and_verified_analysis(tmp_path):
    triggered=threading.Event(); release=threading.Event(); paths=[]
    def fake_capture(a):
        assert (a.hz,a.ms,a.ratio,a.bits,a.mix,a.raw,a.baud)==(443500000,800,8,8,16927,False,500000)
        paths.append(a.output.parent)
        triggered.set(); assert release.wait(timeout=3)
        npz,meta=make_capture(a.output.parent)
        npz.replace(a.output.with_suffix('.npz'))
        meta.replace(a.output.with_suffix('.json'))
        return 0
    jobs=IQCaptureJobs(runner=fake_capture)
    start=jobs.start(owner='a',port='mock-port',hz=443500000,ms=800,fm=True)
    assert start['phase'] in ('preflight','capturing')
    assert triggered.wait(timeout=2)
    assert jobs.unsafe_active()
    assert jobs.current('different-owner')=={'phase':'idle'}
    with pytest.raises(KeyError):jobs.snapshot('different-owner',start['id'])
    with pytest.raises(RuntimeError,match='active or'):
        jobs.start(owner='a',port='mock-port',hz=443500000)
    release.set()
    completed=wait_phase(jobs,'a',start['id'],'complete')
    assert completed['result']['qualified_rf'] is False
    assert completed['result']['fm']['qualified_audio'] is False
    assert completed['result']['capture_checks']['missing_samples']==0
    assert jobs.unsafe_active() is False
    assert not paths[0].exists(), 'capture directory must be deleted after analysis'
    assert 'port' not in completed and 'owner' not in completed


def test_uncertain_capture_blocks_retries_until_read_only_recheck():
    jobs=IQCaptureJobs(runner=lambda a:(_ for _ in ()).throw(RuntimeError('serial downlink stalled')),
                       rechecker=lambda port:{'standby_idle':True,'transmitting':False,'sleeping':False})
    started=jobs.start(owner='a',port='mock-port',hz=144390000)
    result=wait_phase(jobs,'a',started['id'],'uncertain')
    assert 'stalled' in result['error'] and jobs.unsafe_active()
    with pytest.raises(RuntimeError):jobs.start(owner='a',port='mock-port',hz=144390000)
    with pytest.raises(KeyError):jobs.snapshot('b',started['id'])
    with pytest.raises(RuntimeError):jobs.recheck('b','mock-port')
    recovered=jobs.recheck('a','mock-port')
    assert recovered['phase']=='recovered'
    assert not jobs.unsafe_active()
    retry=jobs.start(owner='a',port='mock-port',hz=144390000)
    wait_phase(jobs,'a',retry['id'],'uncertain')


def test_recheck_never_approves_tx_sleep_or_unresponsive_radio():
    jobs=IQCaptureJobs(runner=lambda a:1,
                       rechecker=lambda port:{'standby_idle':True,'transmitting':True,'sleeping':False})
    started=jobs.start(owner='a',port='mock-port',hz=144390000)
    wait_phase(jobs,'a',started['id'],'uncertain')
    with pytest.raises(RuntimeError,match='not confirmed'):
        jobs.recheck('a','mock-port')
    assert jobs.unsafe_active()


@pytest.mark.parametrize('hz,ms,fm',[
    (True,1200,False),(123400000,1200,False),(443500001,1200,False),
    (443500000,499,False),(443500000,3001,False),(443500000,1200,'yes')])
def test_input_validation_has_no_capture_side_effects(hz,ms,fm):
    jobs=IQCaptureJobs(runner=lambda a:(_ for _ in ()).throw(AssertionError('capture called')))
    with pytest.raises(ValueError):jobs.start(owner='a',port='mock',hz=hz,ms=ms,fm=fm)
    assert jobs.current('a')=={'phase':'idle'}


@pytest.fixture
def web_catalog(tmp_path,monkeypatch):
    app=k6_store.create_app(k6_store.ModuleStore(config=tmp_path/'config'))
    client=app.test_client()
    client.post('/settings',data={'port':'mock-port'})
    client.get('/control')
    with client.session_transaction() as sess:token=sess['live_radio_token']
    return app,client,token,monkeypatch


def test_live_capture_gate_off_by_default(web_catalog):
    app,client,token,monkeypatch=web_catalog
    monkeypatch.delenv('FLUX_CATALOG_IQ_LIVE_ENABLED',raising=False)
    assert b'id="iq-live-form"' not in client.get('/control').data
    response=client.post('/control/iq/job/start',json={'token':token,'confirm':'capture','rx_only_ack':True,
                                                       'hz':443500000,'ms':1200,'fm':False})
    assert response.status_code==403
    assert app.config['iq_capture_jobs'].current(token)=={'phase':'idle'}
    assert client.post('/control/iq/job/current',json={}).status_code==403


def test_live_capture_requires_auth_consent_idle_bridge_and_local_client(web_catalog):
    app,client,token,monkeypatch=web_catalog
    monkeypatch.setenv('FLUX_CATALOG_IQ_LIVE_ENABLED','1')
    assert b'id="iq-live-form"' in client.get('/control').data
    route='/control/iq/job/start'
    data={'token':token,'hz':443500000,'ms':1200,'fm':False,
          'confirm':'capture','rx_only_ack':True}
    assert client.post(route,json={}).status_code==403
    assert client.post(route,json={**data,'rx_only_ack':False}).status_code==400
    assert client.post(route,json=data,environ_overrides={'REMOTE_ADDR':'203.0.113.9'}).status_code==403
    assert client.post(route,json=data,headers={'Host':'other.example'}).status_code==403
    class BusyBridge:
        def status(self):return {'state':'running'}
    app.config['rigctld_manager']=BusyBridge()
    assert client.post(route,json=data).status_code==409
    assert app.config['iq_capture_jobs'].current(token)=={'phase':'idle'}


def test_routes_reject_live_controls_during_capture_without_rigctld(web_catalog):
    app,client,token,monkeypatch=web_catalog
    monkeypatch.setenv('FLUX_CATALOG_IQ_LIVE_ENABLED','1')
    release=threading.Event()
    def fake_capture(a):
        assert release.wait(timeout=3)
        return 1
    jobs=IQCaptureJobs(runner=fake_capture,rechecker=lambda port:{'standby_idle':True,'sleeping':False,'transmitting':False})
    app.config['iq_capture_jobs']=jobs
    from test_k6_radio_control_catalog import MockManager,MockLink
    manager=MockManager(MockLink());app.config['rigctld_manager']=manager
    data={'token':token,'hz':443500000,'ms':800,'fm':False,'confirm':'capture','rx_only_ack':True}
    start=client.post('/control/iq/job/start',json=data)
    assert start.status_code==202
    assert jobs.unsafe_active()
    assert client.post('/control/api/status',json={'token':token}).status_code==409
    assert client.post('/control/rigctld/start',json={'token':token,'confirm':'start','listen_port':4533}).status_code==409
    assert manager.calls==[]
    current=client.post('/control/iq/job/current',json={'token':token})
    assert current.json['id']==start.json['id']
    assert client.post('/control/iq/job/status',json={'token':'bad','id':start.json['id']}).status_code==403
    release.set()
    wait_phase(jobs,token,start.json['id'],'uncertain')
    assert client.post('/control/iq/job/start',json=data).status_code==409
    assert client.post('/control/iq/job/recheck',json={'token':token}).status_code==400
    fixed=client.post('/control/iq/job/recheck',json={'token':token,'confirm':'recheck'})
    assert fixed.status_code==200 and fixed.json['phase']=='recovered'
    assert not jobs.unsafe_active()
