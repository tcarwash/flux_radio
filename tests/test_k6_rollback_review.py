import os,json
from pathlib import Path
import pytest
from k6_rollback_review import review
from k6_retained_upgrade import digest

def test_actual_rollback_review():
    backup=os.environ.get('K6_FRESH_BACKUP');rollback=os.environ.get('K6_SIM_ROLLBACK')
    if not backup or not rollback:pytest.skip('set exact private backup and rollback image')
    rollback=Path(rollback)
    r=review(backup,rollback,rollback.with_name('candidate-rollback-receipt.json'))
    assert r['objects']==29 and [p['id'] for p in r['system_pages']]==[18,19,20]
    assert not r['original_system_matches_rollback'] and not r['physical_write_allowed']
    assert not r['exact_system_restore_supported']
    print(json.dumps(r,indent=2))

def test_tampered_backup_refused(tmp_path):
    backup=os.environ.get('K6_FRESH_BACKUP');rollback=os.environ.get('K6_SIM_ROLLBACK')
    if not backup or not rollback:pytest.skip('set exact private backup and rollback image')
    import shutil
    shutil.copytree(backup,tmp_path/'copy',ignore=shutil.ignore_patterns('qualification'))
    dest=tmp_path/'copy';p=dest/'user-bank.bin';b=bytearray(p.read_bytes());b[-1]^=1;p.write_bytes(b)
    rollback=Path(rollback)
    with pytest.raises(ValueError,match='backup identity'):
        review(dest,rollback,rollback.with_name('candidate-rollback-receipt.json'))
