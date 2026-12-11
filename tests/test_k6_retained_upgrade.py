import json
import os
from pathlib import Path
from types import SimpleNamespace
import pytest
from k6_retained_upgrade import review,snapshot,verify_retention,digest
from k6_user_store_migrate import BASE,END,compact,objects,locations
from k6_install import sign,InstallError
from k6_theme_package import pack

def entry(name='surf',code=b'\x70\x47'):
    return dict(id='org.blowfang.k6.'+name,kind='module',level=34,code=code)

def test_snapshot_checks_bytes_not_only_directory(tmp_path):
    raw=compact({0:b'original',200:b'opaque'})[0]
    state={'bank':raw,'cal':b'c'*4096,'build':'old'}
    def read(a,n):
        if a==0:
            full=bytearray(b'\xff'*0x200000);full[BASE:END]=state['bank'];full[0xf000:0x10000]=state['cal'];return bytes(full)
        return state['bank'] if a==BASE else state['cal']
    link=SimpleNamespace(read=read,
                         module_capabilities=lambda:dict(build_id=state['build']))
    path=tmp_path/'retained'
    record=snapshot(link,path,radio_id='B',source_build='old',target_build='new')
    assert len((path/'full-spi.bin').read_bytes())==0x200000
    assert record['full_spi_sha256']==digest((path/'full-spi.bin').read_bytes())
    assert record['radio_writes'] is False and record['kul2_second_pass_identical'] and record['calibration_second_pass_identical']
    state['build']='new'
    verify_retention(link,path,radio_id='B',target_build='new')
    for wrong in ('A','wrong'):
        with pytest.raises(ValueError,match='identity'):
            verify_retention(link,path,radio_id=wrong,target_build='new')
    changed=bytearray(raw);changed[locations(raw)[0][0]]^=1;state['bank']=changed
    assert locations(changed)==locations(raw)
    with pytest.raises(ValueError,match='retained bytes differ'):
        verify_retention(link,path,radio_id='B',target_build='new')
    state['bank']=raw;state['cal']=b'x'*4096
    with pytest.raises(ValueError,match='retained bytes differ'):
        verify_retention(link,path,radio_id='B',target_build='new')

def test_snapshot_rejects_unstable_and_invalid(tmp_path):
    raw=compact({0:b'original'})[0]
    changed=bytearray(raw);changed[locations(raw)[0][0]]^=1
    full=bytearray(b'\xff'*0x200000);full[BASE:END]=raw;full[0xf000:0x10000]=b'c'*4096
    link=SimpleNamespace(read=lambda a,n:bytes(full) if a==0 else changed if a==BASE else b'c'*4096,
                         module_capabilities=lambda:dict(build_id='old'))
    path=tmp_path/'retained'
    with pytest.raises(ValueError,match='unstable'):
        snapshot(link,path,radio_id='B',source_build='old',target_build='new')
    assert not path.exists()

def test_replacement_exact_digest_and_no_marker_stealing():
    e=entry();other=entry('explore_scan')
    old=sign(dict(e,slot=0),2,None)
    marked=sign(dict(other,slot=8,_auto=True),2,None)
    raw=compact({0:old,8:marked,9:b'opaque',16:pack('flux')})[0]
    approved={e['id']:dict(slot=0,sha256=digest(old))}
    r=review(raw,[e,other],pack('flux'),replacements=approved)
    assert [(o['slot'],o['operation']) for o in r['operations']]==[(0,'replace'),(8,'retain'),(16,'retain')]
    assert r['unchanged_objects']==3 and r['original_objects']==4
    assert r['operations'][0]['new_extent'][0] not in {0,1,2,3}
    for bad in ({e['id']:dict(slot=0,sha256='wrong')},
                {e['id']:dict(slot=8,sha256=digest(marked))}):
        with pytest.raises(InstallError):review(raw,[e],pack('flux'),replacements=bad)
    with pytest.raises(InstallError,match='explicit|approval'):
        review(raw,[entry('explore_scan',b'\x00\xbf\x70\x47')],pack('flux'))

def test_first_fit_refuses_full_bank_even_if_replacing_would_fit_after_erase():
    e=entry();old=sign(dict(e,slot=0,_auto=True),2,None)
    # Every sector used: no scratch extent for atomic replacement.
    raw=compact({0:old,**{s:b'x'*4096 for s in range(32,157)}})[0]
    with pytest.raises(InstallError,match='contiguous'):
        review(raw,[entry(code=b'\x00\xbf\x70\x47')],pack('flux'),
               replacements={e['id']:dict(slot=0,sha256=digest(old))})

def test_actual_backup_review():
    path=os.environ.get('K6_RETAINED_SPI')
    catalog=os.environ.get('K6_RESIDENT_CATALOG')
    if not path or not catalog:pytest.skip('set K6_RETAINED_SPI and K6_RESIDENT_CATALOG')
    from k6_live_catalog_plan import catalog_inputs
    full=Path(path).read_bytes()
    assert len(full)==0x200000 and digest(full)=='d6699a6e867e83a6b3699fc6f757b8e2177f73cd853de22723cf15e28ba5f957'
    raw=full[BASE:END];old=objects(raw)
    assert len(old)==28
    catalog=Path(catalog);lock=json.loads((catalog/'research-catalog.json').read_text())
    entries,theme=catalog_inputs(catalog,lock,expected_build=lock['firmware_build_id'])
    approvals={e['id']:dict(slot=s,sha256=digest(old[s])) for e,s in zip(entries,(0,8))}
    report=review(raw,entries,theme,replacements=approvals)
    assert [(o['slot'],o['operation']) for o in report['operations']]==[(0,'replace'),(8,'replace'),(20,'retain')]
    assert report['unchanged_objects']==26 and report['free_sectors']==54
    print(json.dumps(report,indent=2))


def test_unmarked_same_label_is_not_silently_duplicated():
    e=entry(code=b'K6NMSURF'+b'\0'*8+b'\x70\x47')
    old=sign(dict(e,slot=0),1,None)
    with pytest.raises(InstallError,match='matching label'):
        review(compact({0:old})[0],[e],pack('flux'))
