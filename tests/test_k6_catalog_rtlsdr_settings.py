"""Optional, read-only RTL-SDR settings and explicit USB enumeration."""
from pathlib import Path
import ctypes as C
import json
import stat
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_store
import k6_rtlsdr_devices as sdr


class FakeFunc:
    def __init__(self,callback):self.callback=callback
    def __call__(self,*args):return self.callback(*args)


class FakeRTL:
    def __init__(self):
        self.calls=[]
        self.rtlsdr_get_device_count=FakeFunc(lambda:self._count())
        self.rtlsdr_get_device_name=FakeFunc(lambda i:self._name(i))
        self.rtlsdr_get_device_usb_strings=FakeFunc(lambda i,v,p,s:self._strings(i,v,p,s))
    def _count(self):
        self.calls.append('count');return 2
    def _name(self,i):
        self.calls.append(('name',i));return [b'RTL2832 R820T',b'RTL2832 B'][i]
    def _strings(self,i,v,p,s):
        self.calls.append(('strings',i))
        v.value=b'Realtek';p.value=b'USB receiver';s.value=f'XYZ{i}'.encode();return 0
    def rtlsdr_open(self,*args):raise AssertionError('NO USB DEVICE OPENING ALLOWED')
    def rtlsdr_set_center_freq(self,*args):raise AssertionError('NO SDR TUNING ALLOWED')
    def rtlsdr_read_sync(self,*args):raise AssertionError('NO SDR CAPTURE ALLOWED')


def test_explicit_enumeration_never_opens_or_tunes_a_device():
    lib=FakeRTL()
    devices=sdr.enumerate_receivers(library=lib)
    assert len(devices)==2
    assert devices[0]=={'index':0,'name':'RTL2832 R820T','manufacturer':'Realtek',
                        'product':'USB receiver','serial':'XYZ0'}
    assert [x['serial'] for x in devices]==['XYZ0','XYZ1']
    assert lib.calls==['count',('name',0),('strings',0),('name',1),('strings',1)]


def test_librtlsdr_not_installed_is_reported_not_a_crash(monkeypatch):
    monkeypatch.setattr(sdr.C,'CDLL',lambda *args:(_ for _ in ()).throw(OSError('missing')))
    with pytest.raises(RuntimeError,match='not installed'):
        sdr.enumerate_receivers()


@pytest.fixture
def configured(tmp_path):
    app=k6_store.create_app(k6_store.ModuleStore(config=tmp_path/'catalog.json',cache=tmp_path/'cache'))
    client=app.test_client()
    client.get('/settings')
    with client.session_transaction() as session:
        token=session['live_radio_token']
    return app,client,token


def test_settings_page_optional_sdr_does_not_require_serial(configured):
    app,client,token=configured
    html=client.get('/settings').data
    for string in (b'RTL-SDR',b'id="sdr-discover"',b'id="sdr-settings-form"',b'sdr-device-settings.js',
                   b'id="sdr-device-index"',b'No USB scan requested.',b'CardLink'):
        assert string in html
    assert b'data-token="'+token.encode()+b'"' in html
    assert client.get('/').status_code==200


def test_discovery_explicit_local_token_and_no_capture(monkeypatch,configured):
    app,client,token=configured
    requests=[]
    monkeypatch.setattr(sdr,'enumerate_receivers',lambda:requests.append('enumerate') or
                        [{'index':0,'name':'RTL Test','serial':'abc','manufacturer':'','product':''}])
    assert requests==[]  # GET never enumerates
    client.get('/settings')
    assert requests==[]
    assert client.post('/settings/sdr/discover',json={}).status_code==403
    assert client.post('/settings/sdr/discover',json={'token':'wrong'}).status_code==403
    assert client.post('/settings/sdr/discover',json={'token':token},
                       environ_overrides={'REMOTE_ADDR':'203.0.113.4'}).status_code==403
    assert requests==[]
    found=client.post('/settings/sdr/discover',json={'token':token})
    assert found.status_code==200 and found.json['opened'] is False
    assert found.json['devices'][0]['name']=='RTL Test'
    assert requests==['enumerate']


def test_select_and_remember_do_not_modify_serial_settings(configured):
    app,client,token=configured
    assert client.post('/settings',data={'port':'/dev/ttyUSB7','remember_port':'yes'}).status_code==302
    first=app.config['device_settings_path']
    assert json.loads(first.read_text())['port']=='/dev/ttyUSB7'
    saved=client.post('/settings/sdr',data={'token':token,'index':'1','enabled':'yes','remember':'yes'})
    assert saved.status_code==200 and saved.json=={
        'index':1,'enabled':True,'remembered':True,
        'note':'Receiver selection only; no SDR capture or radio control started'}
    assert json.loads(first.read_text())['port']=='/dev/ttyUSB7'
    path=app.config['sdr_settings_path']
    assert json.loads(path.read_text())=={'format':1,'index':1,'enabled':True}
    assert stat.S_IMODE(path.stat().st_mode)==0o600
    html=client.get('/settings').data
    assert b'id="sdr-enabled"' in html and b'checked' in html
    # A new browser session sees the saved number but cannot silently activate
    # a receiver without explicit confirmation.
    new=app.test_client()
    page=new.get('/settings')
    assert b'value="1" list="sdr-index-list"' in page.data
    import re
    checkbox = re.search(rb'<input id="sdr-enabled"[^>]*>', page.data)
    assert checkbox and b'checked' not in checkbox.group(), 'new session must opt in again'
    # Session-only update clears the saved value, leaving the radio port intact.
    result=client.post('/settings/sdr',data={'token':token,'index':'2','remember':'no'})
    assert result.status_code==200 and result.json['enabled'] is False
    assert not path.exists()
    assert json.loads(first.read_text())['port']=='/dev/ttyUSB7'


@pytest.mark.parametrize('payload',[
    {'index':'-1','enabled':'yes','remember':'yes'},
    {'index':'16','enabled':'yes','remember':'yes'},
    {'index':'2.0','enabled':'yes','remember':'no'},
    {'index':'x','enabled':'yes','remember':'no'},
    {'index':'0','enabled':'maybe','remember':'no'},
    {'index':'0','enabled':'yes','remember':'invalid'},
])
def test_bad_sdr_selection_refused_and_no_preferences_written(configured,payload):
    app,client,token=configured
    result=client.post('/settings/sdr',data={'token':token,**payload})
    assert result.status_code==400
    assert not app.config['sdr_settings_path'].exists()


def test_remote_and_bad_csrf_cannot_change_sdr_selection(configured):
    app,client,token=configured
    data={'token':token,'index':'0','enabled':'yes','remember':'yes'}
    assert client.post('/settings/sdr',data={**data,'token':'wrong'}).status_code==403
    assert client.post('/settings/sdr',data=data,environ_overrides={'REMOTE_ADDR':'203.0.113.4'}).status_code==403
    assert client.post('/settings/sdr',data=data,headers={'Host':'untrusted.example'}).status_code==403
    assert not app.config['sdr_settings_path'].exists()


def test_serial_settings_validation_still_renders_with_sdr_context(configured):
    _,client,_=configured
    response=client.post('/settings',data={'port':'','key_file':'dummy'})
    assert response.status_code==400 and b'RTL-SDR' in response.data
