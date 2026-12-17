"""Guard against overclaiming a high-level VREG step as deep-envelope fix."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from ssb_vreg_first_model import compare,merged

def test_new_field_measured_at_paoff_only():
    l=merged()['amp_code_mean_db']
    assert len(l)==5
    assert l['0x22']==0
    assert l['0x1a']<l['0x21']<l['0x22']
    assert l['0x0a']<l['0x12']<l['0x1a']

def test_new_high_level_does_not_change_deep_quantizer_2000():
    r=compare()['comparisons']
    x=r['original_deep'];y=r['fine_added_deep']
    assert x['duty_by_code']['0x12']==100 and x['duty_by_code']['0xa']==100
    assert y['duty_by_code'].get('0x21',0)==0
    assert y['duty_by_code']['0x12']==x['duty_by_code']['0x12']
    assert y['duty_by_code']['0xa']==x['duty_by_code']['0xa']
    for k in ('wanted_1300_dbc','unwanted_300_dbc','usb_lsb_db'):
        assert abs(x[k]-y[k])<1e-8
