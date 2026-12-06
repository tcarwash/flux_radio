"""Pure memory-policy boundary tests; host-only, never flash."""
from tools.k6_sotto_large_arena_preflash_gate import qualify

def test_existing_large_arena_rejected_on_both_memory_headrooms():
    current={'arena_bytes':14976,'ram0_used':3780,'ram0_free':60,
             'stack_reservation':2780,'arena_base':'0x2000195c'}
    q=qualify(current,9968,110920)
    assert q['status']=='BLOCKED' and q['flash_authorized'] is False
    assert len(q['failures'])==2
    assert 'Main stack' in q['failures'][0]
    assert 'Protected RAM0' in q['failures'][1]
    assert q['sotto_pcm_scratch_headroom']==60

def test_very_small_module_arena_is_not_exempt_from_gate():
    q=qualify({'arena_bytes':12800,'ram0_free':412,'stack_reservation':4604},9968,111024)
    assert q['status']=='BLOCKED'
    assert any('arena' in x for x in q['failures'])
    assert any('scratch' in x for x in q['failures'])

def test_passing_memory_still_requires_explicit_install_review():
    q=qualify({'arena_bytes':14976,'ram0_free':300,'stack_reservation':4200},9968,110920)
    assert q['status']=='PASS' and q['physical_trial_authorized'] is False
    assert q['flash_authorized'] is False
