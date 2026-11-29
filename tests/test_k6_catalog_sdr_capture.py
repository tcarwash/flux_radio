"""Exclusive receive-only RTL-SDR Catalog samples; no real USB is opened."""
from __future__ import annotations

import ctypes as C
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_rtlsdr_capture as capture
import k6_rtlsdr_devices as devices
import k6_store


class Fn:
    def __init__(self, fn):
        self.fn=fn
    def __call__(self,*args):
        return self.fn(*args)


class FakeRtl:
    def __init__(self, serial='RTL-123', *,
                 open_result=0, short_read=False, reorder=False):
        self.serial=serial
        self.open_result=open_result
        self.short_read=short_read
        self.reorder=reorder
        self.opened=0
        self.closed=0
        self.calls=[]
        self.rtlsdr_get_device_count=Fn(lambda:1)
        self.rtlsdr_get_device_name=Fn(lambda i:b'RTL-SDR R820T2')
        self.rtlsdr_get_device_usb_strings=Fn(self._strings)
        self.rtlsdr_open=Fn(self._open)
        self.rtlsdr_close=Fn(self._close)
        self.rtlsdr_set_sample_rate=Fn(lambda h,v:self._record('rate',v))
        self.rtlsdr_set_center_freq=Fn(lambda h,v:self._record('tune',v))
        self.rtlsdr_set_tuner_gain_mode=Fn(lambda h,v:self._record('gain_mode',v))
        self.rtlsdr_reset_buffer=Fn(lambda h:self._record('reset'))
        self.rtlsdr_read_sync=Fn(self._read)
        self.rtlsdr_set_bias_tee=Fn(lambda h,v:self._record('bias_tee',v))
        self.rtlsdr_get_sample_rate=Fn(lambda h:capture.SAMPLE_RATE_HZ)
        self.rtlsdr_get_center_freq=Fn(lambda h:443_500_000)
    def _strings(self,i,v,p,s):
        v.value=b'Realtek'
        p.value=b'R820T2'
        s.value=(b'SWAPPED' if self.reorder and self.opened else self.serial.encode())
        return 0
    def _open(self,p,i):
        self.opened+=1
        self.calls.append(('open',i))
        if self.open_result: return self.open_result
        C.cast(p,C.POINTER(C.c_void_p)).contents.value=0x1234
        return 0
    def _close(self,h):
        self.closed+=1
        self.calls.append(('close',))
        return 0
    def _record(self,*args):
        self.calls.append(args)
        return 0
    def _read(self,h,b,n,p):
        self.calls.append(('read',n))
        length=n-2 if self.short_read else n
        C.memset(b,128,length)
        C.cast(p,C.POINTER(C.c_int)).contents.value=length
        return 0


def test_short_capture_fixed_size_identity_and_receive_only(tmp_path):
    lib=FakeRtl()
    iq,report=capture.capture_iq(
        index=0,serial='RTL-123',center_hz=443_500_000,
        duration_ms=128,lock_path=tmp_path/'lease',library=lib)
    assert len(iq)==2*capture.BLOCK_BYTES
    assert iq[:8]==bytes([128]*8)
    assert report['samples_complex']==128*1024
    assert report['sha256']==hashlib.sha256(iq).hexdigest()
    assert report['receive_only'] and not report['transmission_allowed']
    assert report['stored_on_server'] is False
    assert lib.opened==lib.closed==1
    assert ('bias_tee',0) in lib.calls
    assert ('gain_mode',0) in lib.calls
    assert lib.calls.count(('read',capture.BLOCK_BYTES))==2
    assert (tmp_path/'lease').stat().st_mode & 0o777==0o600


@pytest.mark.parametrize('wrong',[
    {'index':True}, {'index':17}, {'serial':''}, {'serial':'RTL-123\n'},
    {'center_hz':True}, {'center_hz':9_999},
    {'duration_ms':0}, {'duration_ms':513}, {'duration_ms':True},
])
def test_bad_parameters_never_open(wrong,tmp_path):
    opts=dict(index=0,serial='RTL-123',center_hz=443_500_000,
              duration_ms=128)
    opts.update(wrong)
    lib=FakeRtl()
    with pytest.raises(ValueError):
        capture.capture_iq(**opts,lock_path=tmp_path/'lease',library=lib)
    assert lib.opened==0


def test_index_or_serial_change_before_open_is_denied(tmp_path):
    lib=FakeRtl(serial='OTHER')
    with pytest.raises(RuntimeError,match='identity'):
        capture.capture_iq(index=0,serial='RTL-123',center_hz=443_500_000,
                           duration_ms=128,lock_path=tmp_path/'lease',library=lib)
    assert lib.opened==0


def test_identity_swap_after_open_closes_without_read(tmp_path):
    lib=FakeRtl(reorder=True)
    with pytest.raises(RuntimeError,match='identity'):
        capture.capture_iq(index=0,serial='RTL-123',center_hz=443_500_000,
                           duration_ms=128,lock_path=tmp_path/'lease',library=lib)
    assert lib.opened==lib.closed==1
    assert not any(call[0]=='read' for call in lib.calls)


def test_busy_lease_does_not_open_device(tmp_path):
    lib=FakeRtl()
    lease=tmp_path/'lease'
    with capture.exclusive_capture(lease):
        with pytest.raises(capture.CaptureBusy):
            capture.capture_iq(index=0,serial='RTL-123',center_hz=443_500_000,
                               duration_ms=128,lock_path=lease,library=lib)
    assert lib.opened==0
    # Lock actually released for the following short capture.
    iq,_=capture.capture_iq(index=0,serial='RTL-123',center_hz=443_500_000,
                            duration_ms=128,lock_path=lease,library=lib)
    assert len(iq)==2*capture.BLOCK_BYTES


def test_failed_open_and_short_read_cleanup(tmp_path):
    lib=FakeRtl(open_result=-6)
    with pytest.raises(capture.CaptureBusy):
        capture.capture_iq(index=0,serial='RTL-123',center_hz=443_500_000,
                           duration_ms=128,lock_path=tmp_path/'lease',library=lib)
    assert lib.opened==1 and lib.closed==0
    lib=FakeRtl(short_read=True)
    with pytest.raises(RuntimeError,match='Short or failed'):
        capture.capture_iq(index=0,serial='RTL-123',center_hz=443_500_000,
                           duration_ms=128,lock_path=tmp_path/'lease',library=lib)
    assert lib.opened==lib.closed==1


def test_non_unique_serial_never_opens(tmp_path):
    class Duplicate(FakeRtl):
        def __init__(self):
            super().__init__()
            self.rtlsdr_get_device_count=Fn(lambda:2)
    lib=Duplicate()
    with pytest.raises(RuntimeError,match='not unique'):
        capture.capture_iq(index=0,serial='RTL-123',center_hz=443_500_000,
                           duration_ms=128,lock_path=tmp_path/'lease',library=lib)
    assert lib.opened==0


def test_killable_child_timeout_and_corrupt_output(monkeypatch,tmp_path):
    def timeout(*args,**kwargs):
        raise subprocess.TimeoutExpired('python',capture.CHILD_TIMEOUT_SECONDS)
    monkeypatch.setattr(capture.subprocess,'run',timeout)
    with pytest.raises(RuntimeError,match='timed out'):
        capture.run_capture_child(index=0,serial='RTL-123',center_hz=443_500_000,
                                  duration_ms=128,lock_path=tmp_path/'lease')
    monkeypatch.setattr(capture.subprocess,'run',lambda *a,**kw:
        subprocess.CompletedProcess(a[0],0,stdout=b'wrong',stderr=b'{"bytes":5,"sha256":"oops"}'))
    with pytest.raises(RuntimeError,match='incomplete, mismatched or corrupt'):
        capture.run_capture_child(index=0,serial='RTL-123',center_hz=443_500_000,
                                  duration_ms=128,lock_path=tmp_path/'lease')


def test_driver_diagnostics_and_metadata_validation(monkeypatch,tmp_path):
    data=bytes([127,128])*65536
    report={
        'device_index':0, 'receiver_serial':'RTL-123',
        'center_hz':443_500_000,'duration_ms':128,
        'sample_rate_hz':capture.SAMPLE_RATE_HZ,'bytes':len(data),
        'sha256':hashlib.sha256(data).hexdigest()}
    diag=b'Found Rafael Micro R820T tuner\nPLL not locked!\n'
    def process(*args,**kw):
        return subprocess.CompletedProcess(
            args[0],0,stdout=data,
            stderr=diag+capture.META_PREFIX.encode()+json.dumps(report).encode()+b'\n')
    monkeypatch.setattr(capture.subprocess,'run',process)
    samples,meta=capture.run_capture_child(
        index=0,serial='RTL-123',center_hz=443_500_000,
        duration_ms=128,lock_path=tmp_path/'lease')
    assert samples==data and meta==report
    report['receiver_serial']='WRONG'
    with pytest.raises(RuntimeError,match='mismatched'):
        capture.run_capture_child(index=0,serial='RTL-123',center_hz=443_500_000,
                                  duration_ms=128,lock_path=tmp_path/'lease')


def test_receiver_specific_lease_path_is_profile_independent(tmp_path):
    a=capture.receiver_lease_path('RTL-123',runtime_dir=tmp_path)
    b=capture.receiver_lease_path('RTL-123',runtime_dir=tmp_path)
    other=capture.receiver_lease_path('OTHER',runtime_dir=tmp_path)
    assert a==b and a!=other
    assert a.parent==tmp_path
    assert 'RTL-123' not in str(a) # hide the literal hardware serial in filenames


@pytest.fixture
def site(tmp_path):
    app=k6_store.create_app(k6_store.ModuleStore(
        config=tmp_path/'catalog.json',cache=tmp_path/'cache'))
    client=app.test_client()
    client.get('/settings')
    with client.session_transaction() as session:
        token=session['live_radio_token']
    return app,client,token


def request_body(token,mode='preview'):
    return dict(token=token,mode=mode,center_hz=443_500_000,duration_ms=128)


def test_capture_requires_explicit_discover_enable_and_token(monkeypatch,site):
    app,client,token=site
    assert client.get('/settings/sdr/capture').status_code==405
    assert client.post('/settings/sdr/capture',json=request_body(token)).status_code==409
    assert client.post('/settings/sdr/capture',json=request_body('wrong')).status_code==403
    assert client.post('/settings/sdr/capture',json=request_body(token),
                       environ_overrides={'REMOTE_ADDR':'203.0.113.8'}).status_code==403
    monkeypatch.setenv('FLUX_CATALOG_COOP_REMOTE','1')
    assert client.post('/settings/sdr/capture',json=request_body(token),
                       environ_overrides={'REMOTE_ADDR':'203.0.113.8'}).status_code==403
    monkeypatch.setattr(devices,'enumerate_receivers',lambda:[dict(
        index=0,name='R820T',manufacturer='Realtek',product='RTL',serial='RTL-123')])
    assert client.post('/settings/sdr/discover',json={'token':token}).status_code==200
    assert client.post('/settings/sdr/capture',json=request_body(token)).status_code==409
    assert client.post('/settings/sdr',data={
        'token':token,'index':'0','enabled':'yes','remember':'no'}).status_code==200
    raw=bytes([128,128])*65536
    calls=[]
    def mock_capture(**kwargs):
        calls.append(kwargs)
        return raw,{
            'sha256':hashlib.sha256(raw).hexdigest(),'center_hz':443_500_000,
            'sample_rate_hz':capture.SAMPLE_RATE_HZ,'samples_complex':65536,
            'bytes':len(raw),'rms_adc_counts':0.707,'clipping_fraction':0.0}
    monkeypatch.setattr(capture,'run_capture_child',mock_capture)
    result=client.post('/settings/sdr/capture',json=request_body(token))
    assert result.status_code==200 and result.json['report']['bytes']==len(raw)
    assert result.json['no_server_storage']
    assert len(calls)==1 and calls[0]['serial']=='RTL-123'
    assert calls[0]['lock_path']==capture.receiver_lease_path('RTL-123')
    result=client.post('/settings/sdr/capture',json=request_body(token,'download'))
    assert result.status_code==200 and result.data==raw
    assert result.headers['X-IQ-SHA256']==hashlib.sha256(raw).hexdigest()
    assert result.headers['Cache-Control'].startswith('private, no-store')
    assert result.headers['X-Content-Type-Options']=='nosniff'
    assert len(calls)==2  # explicit per-click capture; no automatic polling
    with client.session_transaction() as session:
        assert 'sdr_capture_identity' in session
    client.post('/settings/sdr',data={
        'token':token,'index':'0','enabled':'no','remember':'no'})
    assert client.post('/settings/sdr/capture',json=request_body(token)).status_code==409
    assert len(calls)==2


def test_discovery_failure_and_saved_index_do_not_authorize_capture(monkeypatch,site):
    app,client,token=site
    # Merely remembering index does not authorize capture in a new session.
    result=client.post('/settings/sdr',data={
        'token':token,'index':'0','enabled':'yes','remember':'yes'})
    assert result.status_code==200
    assert client.post('/settings/sdr/capture',json=request_body(token)).status_code==409
    monkeypatch.setattr(devices,'enumerate_receivers',lambda:(_ for _ in ()).throw(RuntimeError('no dongles')))
    assert client.post('/settings/sdr/discover',json={'token':token}).status_code==503
    assert client.post('/settings/sdr/capture',json=request_body(token)).status_code==409


def test_invalid_frequency_and_duration_do_not_invoke_capture(monkeypatch,site):
    app,client,token=site
    monkeypatch.setattr(devices,'enumerate_receivers',lambda:[dict(index=0,name='Test',serial='RTL-123')])
    client.post('/settings/sdr/discover',json={'token':token})
    client.post('/settings/sdr',data={
        'token':token,'index':'0','enabled':'yes','remember':'no'})
    monkeypatch.setattr(capture,'run_capture_child',lambda **kwargs:
        (_ for _ in ()).throw(AssertionError('unexpected hardware capture')))
    for bad in (dict(duration_ms=999),dict(center_hz='443500000'),dict(center_hz=0),
                dict(duration_ms=True),dict(mode='transmit')):
        data=request_body(token);data.update(bad)
        assert client.post('/settings/sdr/capture',json=data).status_code==400


def test_settings_ui_has_two_explicit_capture_buttons(site):
    app,client,token=site
    html=client.get('/settings').data
    for text in (b'id="sdr-capture-preview"',b'id="sdr-capture-download"',
                 b'id="sdr-capture-frequency"',b'no SDR opened',
                 b'An RTL-SDR cannot transmit'):
        assert text in html
    js=(ROOT/'tools/k6_store_templates/static/sdr-device-settings.js').read_text()
    assert "capture('preview')" in js
    assert "capture('download')" in js
    assert "sdr-capture-preview" in js
