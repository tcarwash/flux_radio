"""Size-profile gates must be explicit and fail before generated-source writes."""
import os
from pathlib import Path
import subprocess
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
BUILD=ROOT/'firmware/k6-aura/build-fd6818b.sh'

@pytest.mark.parametrize('flags,message', [
    ({'K6_COMPACT_UI':'1','K6_FONT_SUBSET':'0'},'requires font subset'),
    ({'K6_COMPACT_UI':'0','K6_RASTER_PACKBITS':'1'},'Invalid compact UI'),
    ({'K6_COMPACT_UI':'1','K6_FONT_SUBSET':'1','K6_RASTER_PACKBITS':'1','K6_RASTER_BOOT':'0'},'requires raster boot'),
    ({'K6_C_LTO':'3'},'Invalid C LTO'),
])
def test_invalid_size_profile(flags,message):
    env={**os.environ,'K6_COMPACT_UI':'0','K6_RASTER_PACKBITS':'0','K6_SCAN_DSP':'0','K6_LIVE_SERIAL':'0','K6_C_LTO':'0',**flags}
    r=subprocess.run(['sh',str(BUILD)],env=env,capture_output=True,text=True)
    assert r.returncode==2 and message in r.stderr

@pytest.mark.parametrize('flags',[{'K6_COMPACT_UI':'1'},{'K6_C_LTO':'2'}])
def test_size_profile_not_admitted_to_catalog(flags):
    r=subprocess.run([sys.executable,str(ROOT/'tools/k6_pack_build.py'),'base'],env={**os.environ,**flags},capture_output=True,text=True)
    assert r.returncode!=0 and 'link-test-only' in r.stderr

def test_shared_size_overlay_runs_before_first_link_and_after_regeneration():
    s=BUILD.read_text()
    assert s.count('apply_size_ui\n')==2
    assert s.index('apply_size_ui\n') < s.index('"$K6_CARGO" build --release')
    assert s.index('apply_size_ui\n',s.index('for pass in 1 2 3')) > s.index('apply-raster-boot.py',s.index('for pass in 1 2 3'))
    assert 'requires a clean pinned generated Aura checkout' in s
    assert 'case "${K6_C_LTO:-0}" in' in (ROOT/'tools/k6_build.sh').read_text()
    assert '__attribute__((used, retain))' in (ROOT/'c/k6/k6_mod.c').read_text()
