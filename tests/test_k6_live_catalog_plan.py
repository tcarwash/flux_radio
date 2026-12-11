"""Offline catalog merge regression, including exact previous catalog artifacts."""
import json
import os
from pathlib import Path
import sys
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from k6_live_catalog_plan import plan,catalog_inputs
from k6_user_store_migrate import compact,objects
from k6_install import InstallError,sign
from k6_theme_package import pack
from k6_feature_packs import DEFAULT_THEME

def entry(id='org.blowfang.k6.test',code=b'\x70\x47'):
    return dict(id=id,code=code,kind='module',level=1)

def test_preserves_opaque_reserved_and_blank_objects():
    old={0:b'\xff'*16384,9:b'opaque page',200:b'unknown',16:pack(DEFAULT_THEME,'old')}
    raw=compact(old)[0]
    bank,r=plan(raw,[entry()],pack(DEFAULT_THEME,'new'))
    assert all(objects(bank)[i]==b for i,b in old.items())
    assert r['preserved_objects']==4 and r['objects']==6
    assert r['catalog'][0]['slot']==1
    assert r['catalog'][1]['slot']==17
    assert r['research_only'] and not r['physical_write_allowed']

def test_idempotent_and_reject_different_version():
    e=entry();theme=pack(DEFAULT_THEME)
    bank,r=plan(compact({})[0],[e],theme)
    b2,r2=plan(bank,[e],theme)
    assert b2==bank and all(x['operation']=='retain' for x in r2['catalog'])
    with pytest.raises(InstallError,match='explicit review'):
        plan(bank,[entry(code=b'\x00\xbf\x70\x47')],theme)

def test_full_or_duplicate_refused():
    e=entry();theme=pack(DEFAULT_THEME)
    raw=compact({i:b'\xff'*64 for i in (*range(9),*range(16,32))})[0]
    with pytest.raises(InstallError,match='no unoccupied'):
        plan(raw,[e],theme)
    a=sign(dict(e,slot=0,_auto=True),1,None)
    b=sign(dict(e,slot=1,_auto=True),1,None)
    with pytest.raises(InstallError,match='ambiguous'):
        plan(compact({0:a,1:b})[0],[e],theme)

def test_actual_catalog():
    root=os.environ.get('K6_RESEARCH_CATALOG')
    if not root:pytest.skip('set K6_RESEARCH_CATALOG')
    root=Path(root);lock=json.loads((root/'pack.lock.json').read_text())
    entries,theme=catalog_inputs(root,lock)
    # Mix reserved and unrelated objects, including fully erased-looking data.
    old={9:b'old page',0:b'\xff'*4096,200:b'opaque',16:pack(DEFAULT_THEME,'existing')}
    raw=compact(old)[0]
    bank,r=plan(raw,entries,theme)
    assert r['preserved_objects']==4 and r['objects']==7
    assert all(objects(bank)[i]==b for i,b in old.items())
    surf,explore,theme=r['catalog']
    assert surf['bytes']==9668 and not surf['live_eligible']
    assert explore['bytes']==3522 and explore['live_eligible']
    assert not theme['live_eligible']
    assert plan(bank,entries,objects(bank)[theme['slot']])[0]==bank
    print(json.dumps(r,indent=2))


def test_resident_catalog_exact_build_and_legacy_ceiling():
    root=os.environ.get('K6_RESIDENT_CATALOG')
    if not root:pytest.skip('set K6_RESIDENT_CATALOG')
    root=Path(root)
    lock=json.loads((root/'research-catalog.json').read_text())
    from k6_pack_install import PackError
    with pytest.raises(PackError,match='exact research build'):
        catalog_inputs(root,lock)
    with pytest.raises(PackError,match='exact research build'):
        catalog_inputs(root,lock,expected_build='bad')
    entries,theme=catalog_inputs(root,lock,expected_build=lock['firmware_build_id'])
    assert [e['level'] for e in entries]==[34,21]
    with pytest.raises(InstallError,match='unsupported'):
        plan(compact({})[0],entries,theme)
    bank,r=plan(compact({})[0],entries,theme,api_max=34)
    assert [(m['bytes'],m['live_eligible']) for m in r['catalog'][:2]]==[(3540,True),(3522,True)]
    assert not (root/'pack.lock.json').exists() and not (root/'firmware.bin').exists()
    assert plan(bank,entries,theme,api_max=34)[0]==bank
    bad=json.loads(json.dumps(lock));bad['modules'][0]['source']='c/k6/mod/surf.c'
    with pytest.raises(PackError,match='wrong resident'):
        catalog_inputs(root,bad,expected_build=lock['firmware_build_id'])
