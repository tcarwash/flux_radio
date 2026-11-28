"""Cleanup never formats the bank, removes unknown objects or trusts names alone."""
from pathlib import Path
import json, sys
from contextlib import nullcontext
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_catalog_refresh as refresh
from k6_install import k6mod, Serials, InstallError, auto_marker

def binary(name='ONE', tail=b'\x70\x47'):
    return b'K6NM'+name.encode().ljust(12,b'\0')+tail

def bundle(root, name='ONE', mid='org.test.one', status='tested', level=21, code=None, **kw):
    path=root/mid
    path.mkdir(parents=True,exist_ok=True)
    code=code or binary(name,b'\x01\x20\x70\x47')
    (path/'module.bin').write_bytes(code)
    entry=dict(id=mid,kind='module',file='module.bin',name=name,level=level)
    (path/'manifest.json').write_text(json.dumps(dict(format=1,library=[entry],sha256={'module.bin':refresh.digest(code)})))
    return dict(bundle={'path':path},path=path,status=status,title=name,required_caps=['module_loader'],**kw)

def image(slot,mid='org.test.one',name='ONE',level=21):
    return k6mod.image(binary(name)+auto_marker(mid),16,100,None,level=level,lib=slot)

class Radio:
    def __init__(self):
        self.bank={0:image(0),1:b'\xab'*16384,16:b'K6T\x09'+b'\0'*20,
                   17:image(17,'org.test.unmatched','ONE'),
                   18:image(18,'org.test.large','LARGE'),
                   19:image(19,'org.test.experimental','EXP'),
                   20:image(20,'org.test.high','HIGH')}
        self.writes=[]
    def status(self):return dict(standby_idle=True,transmitting=False,sleeping=False)
    def module_capabilities(self,key=None):return dict(cable_only=True,module_loader=True,module_api_max=25,build_id='0102030405060708')
    def info(self):return dict(protocol=5,arena=11776,slots=32,build_id=bytes.fromhex('0102030405060708'))
    def library_limit(self):return 7168
    def library_directory(self):
        pos=8192; d={}
        for slot,blob in sorted(self.bank.items()):
            d[slot]=(pos,len(blob));pos+=((len(blob)+4095)//4096)*4096
        return d
    def library_read(self,slot,n):return self.bank[slot][:n]
    def serial_watermark(self):return 100
    def mutate_library(self,blob):
        assert blob[13]==1
        self.writes.append(blob)
        self.bank[blob[15]]=blob
        return {'verified':True}

def test_preview_and_refresh_only_verified_matching_modules(tmp_path):
    r=Radio()
    repos=[bundle(tmp_path),bundle(tmp_path,'LARGE','org.test.large',code=binary('LARGE',bytes(7300))),
           bundle(tmp_path,'EXP','org.test.experimental',status='experimental'),
           bundle(tmp_path,'HIGH','org.test.high',level=26)]
    old=r.bank.copy()
    rows,plan,_,fingerprint=refresh.plan_refresh(r,repos,tmp_path)
    assert not r.writes and r.bank==old
    assert [s for s,*_ in plan]==[0]
    reasons={row['slot']:row['reason'] for row in rows}
    assert 'No eligible' in reasons[17] and 'limit' in reasons[18] and 'No eligible' in reasons[19] and 'API' in reasons[20]
    assert refresh.apply_refresh(r,repos,tmp_path,'',False,fingerprint,Serials(100))==[0]
    assert r.bank[0]!=old[0] and len(r.writes)==1
    assert all(r.bank[s]==b for s,b in old.items() if s!=0)
    assert int.from_bytes(r.bank[0][8:12],'little')==101
    assert [s for s,*_ in refresh.plan_refresh(r,repos,tmp_path,experimental=True)[1]]==[0,19]

def test_changed_preview_rejected_and_duplicate_identity_skipped(tmp_path):
    r=Radio();repos=[bundle(tmp_path)]
    fingerprint=refresh.plan_refresh(r,repos,tmp_path)[3]
    r.bank[2]=image(2)
    with pytest.raises(InstallError,match='Preview'):
        refresh.apply_refresh(r,repos,tmp_path,'',False,fingerprint,Serials(100))
    assert not r.writes
    rows,plan,_,_=refresh.plan_refresh(r,repos,tmp_path)
    assert not plan and all(row['reason']=='Duplicate installed identity' for row in rows if row['slot'] in (0,2))

def test_corrupt_envelope_and_bundle_not_replaced(tmp_path):
    r=Radio();repos=[bundle(tmp_path)]
    r.bank[0]=r.bank[0][:-1]+bytes([r.bank[0][-1]^1])
    assert not refresh.plan_refresh(r,repos,tmp_path)[1]
    r.bank[0]=image(0)
    (repos[0]['bundle']['path']/'module.bin').write_bytes(binary('ONE',b'\x00'*8))
    assert not refresh.plan_refresh(r,repos,tmp_path)[1]

def test_cleanup_route_confirmation_and_csrf(tmp_path,monkeypatch):
    import k6_store,k6_port_lock,k6_install,k6_live
    radio=Radio();repo=bundle(tmp_path)
    monkeypatch.setattr(k6_port_lock,'serial_lock',lambda *a,**k:nullcontext())
    monkeypatch.setattr(k6_install,'open_port',lambda *a,**k:nullcontext())
    monkeypatch.setattr(k6_live,'LiveLink',lambda *a,**k:radio)
    store=k6_store.ModuleStore(config=tmp_path/'config')
    monkeypatch.setattr(store,'catalog',lambda:[repo])
    client=k6_store.create_app(store).test_client()
    client.post('/settings',data={'port':'mock-port'})
    assert b'Preview cleanup' in client.get('/radio').data
    with client.session_transaction() as session:token=session['live_radio_token']
    assert client.post('/radio/cleanup',data={'mode':'preview'}).status_code==403
    assert client.post('/radio/cleanup',data={'mode':'apply','token':token}).status_code==400
    page=client.post('/radio/cleanup',data={'mode':'preview','token':token})
    assert page.status_code==200 and b'Reinstall 1 module(s)' in page.data and not radio.writes
    with client.session_transaction() as session:fingerprint=session['cleanup_preview']['fingerprint']
    response=client.post('/radio/cleanup',data={'mode':'apply','token':token,'fingerprint':fingerprint})
    assert response.status_code==200 and len(radio.writes)==1
    assert client.post('/radio/cleanup',data={'mode':'apply','token':token,'fingerprint':fingerprint}).status_code==400
    assert client.post('/radio/cleanup',data={'mode':'preview','token':token},environ_overrides={'REMOTE_ADDR':'198.51.100.7'}).status_code==403


def test_curated_local_source_rebuilt_and_fingerprinted(tmp_path,monkeypatch):
    local=tmp_path/'local-modules'
    repo=bundle(local,source_module='one',expected_api=21)
    src=tmp_path/'c/k6/mod/one.c'
    src.parent.mkdir(parents=True)
    src.write_text('#define K6_MODULE_LEVEL 21\n')
    manifest=repo['bundle']['path']/'manifest.json'
    m=json.loads(manifest.read_text());m['flux_source_module']='one'
    manifest.write_text(json.dumps(m))
    current=[binary('ONE',b'\x03\x20\x70\x47')]
    monkeypatch.setattr(k6mod,'build',lambda path:(current[0],16))
    r=Radio()
    _,plan,_,fingerprint=refresh.plan_refresh(r,[repo],tmp_path)
    assert plan[0][3][16:-32]==current[0]
    current[0]=binary('ONE',b'\x04\x20\x70\x47')
    with pytest.raises(InstallError,match='Preview'):
        refresh.apply_refresh(r,[repo],tmp_path,'',False,fingerprint,Serials(100))
    assert not r.writes

def test_copy_on_write_requires_free_extent(tmp_path):
    r=Radio();repos=[bundle(tmp_path)]
    r.bank={0:image(0)}
    for slot in range(32,157):r.bank[slot]=bytes(4096)
    rows,plan,_,_=refresh.plan_refresh(r,repos,tmp_path)
    assert not plan and rows[0]['reason']=='No contiguous copy-on-write space'
    assert not r.writes
