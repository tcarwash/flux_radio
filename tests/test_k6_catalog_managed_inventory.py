"""My Radio inventory reuses the managed Hamlib live link instead of colliding.

No hardware, serial device or external subprocess is used in these tests.
"""
from pathlib import Path
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_store
import k6_install


@pytest.fixture()
def client(tmp_path):
    app=k6_store.create_app(k6_store.ModuleStore(
        config=tmp_path/'catalog.json',cache=tmp_path/'cache'))
    client=app.test_client()
    assert client.post('/settings',data={'port':'/dev/ttyUSB5'}).status_code==302
    return app,client


def test_inventory_reuses_managed_live_link_and_renders_existing_slots(
        monkeypatch,client):
    app,browser=client
    manager=app.config['rigctld_manager']
    seen=[]
    class Link:
        def status(self):
            seen.append('status')
            return {'standby_idle':True}
    def with_link(port,operation):
        seen.append(('with_link',port))
        return operation(Link())
    monkeypatch.setattr(manager,'status',lambda:{
        'state':'running','serial_port':'/dev/ttyUSB5'})
    monkeypatch.setattr(manager,'with_link',with_link)
    def report(link,log,*,live=False):
        seen.append(('report_library',live))
        log('Flux live serial, storage protocol 5, build ID 0123456789abcdef')
        log('slot 16 module TestModule 76 B code, serial 22')
        log('slot 17 protected Internal object 24 B code, serial 0')
    monkeypatch.setattr(k6_install,'report_library',report)
    monkeypatch.setattr(k6_store.subprocess,'run',lambda *a,**kw:
        (_ for _ in ()).throw(AssertionError('must not open another serial process')))
    result=browser.post('/radio')
    assert result.status_code==200
    assert b'TestModule' in result.data
    assert b'name="slot" value="16"' in result.data
    assert b'name="slot" value="17"' not in result.data
    assert seen==[('with_link','/dev/ttyUSB5'),'status',('report_library',True)]


@pytest.mark.parametrize('phase',['starting','stopping'])
def test_transition_refuses_inventory_without_opening_competing_process(
        monkeypatch,client,phase):
    app,browser=client
    manager=app.config['rigctld_manager']
    monkeypatch.setattr(manager,'status',lambda:{'state':phase,'serial_port':'/dev/ttyUSB5'})
    def blocked(port,operation):
        raise k6_install.InstallError('Rigctld is changing state; try again')
    monkeypatch.setattr(manager,'with_link',blocked)
    monkeypatch.setattr(k6_store.subprocess,'run',lambda *a,**kw:
        (_ for _ in ()).throw(AssertionError('must not open competing process')))
    page=browser.post('/radio')
    assert page.status_code==200
    assert b'Rigctld is changing state' in page.data
    assert b'Remove selected' not in page.data


def test_failed_managed_read_cannot_display_partial_inventory(
        monkeypatch,client):
    app,browser=client
    manager=app.config['rigctld_manager']
    monkeypatch.setattr(manager,'status',lambda:{'state':'running','serial_port':'/dev/ttyUSB5'})
    def with_link(port,operation):
        class Link:
            def status(self): return {'standby_idle':True}
        return operation(Link())
    monkeypatch.setattr(manager,'with_link',with_link)
    def failure(link,log,*,live=False):
        log('slot 16 module Partial 76 B code, serial 22')
        raise k6_install.InstallError('live read failed halfway')
    monkeypatch.setattr(k6_install,'report_library',failure)
    monkeypatch.setattr(k6_store.subprocess,'run',lambda *a,**kw:
        (_ for _ in ()).throw(AssertionError('must not retry via subprocess')))
    page=browser.post('/radio')
    assert page.status_code==200
    assert b'live read failed halfway' in page.data
    assert b'name="slot" value="16"' not in page.data


def test_legacy_inventory_requires_stopping_managed_bridge_first(
        monkeypatch,client):
    app,browser=client
    manager=app.config['rigctld_manager']
    monkeypatch.setattr(manager,'status',lambda:{
        'state':'running','serial_port':'/dev/ttyUSB5'})
    monkeypatch.setattr(manager,'with_link',lambda *args:
        (_ for _ in ()).throw(AssertionError('legacy must not share live link')))
    monkeypatch.setattr(k6_store.subprocess,'run',lambda *a,**kw:
        (_ for _ in ()).throw(AssertionError('must not contend over the port')))
    response=browser.post('/radio',data={'legacy':'1'})
    assert response.status_code==409
    assert b'Stop the Catalog Hamlib bridge' in response.data


def test_stopped_manager_keeps_original_live_cli_flow(monkeypatch,client):
    app,browser=client
    monkeypatch.setattr(app.config['rigctld_manager'],'status',lambda:{'state':'stopped'})
    calls=[]
    def run(command,**kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command,0,
            'Flux live serial, storage protocol 5, build ID 0123456789abcdef\n','')
    monkeypatch.setattr(k6_store.subprocess,'run',run)
    assert browser.post('/radio').status_code==200
    assert len(calls)==1 and '--legacy' not in calls[0]
