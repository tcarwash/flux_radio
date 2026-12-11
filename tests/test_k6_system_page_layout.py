"""Offline page registry rejects incompatible, malformed and incomplete sets."""
import sys,struct,os,subprocess
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from k6_system_page_layout import layout,validate_pages,pack_research_bank,rust_registry
from modem import k6mod
BASE=0x20001804;BUILD=b'fft-test'


def page(id,*,offset=None,count=None,body_len=2,build=BUILD,entry=None):
    p=layout()[1].get(id,{'offset':0,'functions':1})
    org=BASE+(p['offset'] if offset is None else offset)+16;n=p['functions'] if count is None else count
    start=org+8+4*n
    code=struct.pack('<II',0x504b|id<<16|n<<24,org)+struct.pack('<'+'I'*n,*([start|1 if entry is None else entry]*n))+b'\x70\x47'*(body_len//2)+build
    return k6mod.image(code,0,1,None,level=1,lib=0,page=True,magic=b'K6S')


def test_complete_bank():
    images=[page(i) for i in (21,18,20)]
    assert validate_pages(images,BASE,BUILD)=={18,20,21}
    bank=pack_research_bank(images,BASE,BUILD)
    assert len(bank)==0x64000 and bank[:12]==b'KSD1'+BUILD
    for p in images:
        addr,n=struct.unpack_from('<II',bank,16+8*p[18]);assert bank[addr-0x19c000:addr-0x19c000+n]==p
    assert bank[16+8*19:24+8*19]==b'\xff'*8
    assert '21 => Some((8044,2048,1))' in rust_registry()

@pytest.mark.parametrize('bad',[lambda:page(19),lambda:page(21,offset=0),lambda:page(21,count=2),lambda:page(21,entry=0x08002001),lambda:page(21,body_len=2048),lambda:page(21,build=b'wrong-id'),lambda:page(21)[:-1],lambda:page(21)[:-1]+bytes([page(21)[-1]^1])])
def test_reject_bad(bad):
    with pytest.raises(ValueError):validate_pages([bad()],BASE,BUILD,require_complete=False)


def test_duplicate_and_missing():
    with pytest.raises(ValueError):validate_pages([page(18),page(18)],BASE,BUILD,require_complete=False)
    with pytest.raises(ValueError):pack_research_bank([page(18),page(20)],BASE,BUILD)


def test_foreground_profile_gate():
    env={**os.environ,'K6_FOREGROUND_PAGES':'1','K6_CHANNEL_PAGE':'0','K6_SETTINGS_PAGE':'0','K6_SCAN_FFT_PAGE':'0','K6_SCAN_DSP':'0','K6_LIVE_SERIAL':'0'}
    r=subprocess.run(['sh',str(ROOT/'firmware/k6-aura/build-fd6818b.sh')],env=env,capture_output=True,text=True)
    assert r.returncode==2 and 'Foreground pages require channel and settings pages' in r.stderr
    r=subprocess.run([sys.executable,str(ROOT/'tools/k6_pack_build.py'),'base'],env=env,capture_output=True,text=True)
    assert r.returncode!=0 and 'FFT system page is link-test-only' in r.stderr


def test_designer_page_requires_complete_registered_profile():
    from k6_theme_page_probe import build
    p=layout(True,True)[1][23]
    assert p['offset']==0 and p['capacity']==4096 and p['lease']=='theme-parse'
    image=k6mod.image(build(BASE+16)+BUILD,0,1,None,level=1,lib=0,page=True,magic=b'K6S')
    assert validate_pages([image],BASE,BUILD,require_complete=False,include_draw=True,include_theme=True)=={23}
    with pytest.raises(ValueError):validate_pages([image],BASE,BUILD,require_complete=False,include_draw=True)
    with pytest.raises(ValueError):layout(False,True)
    with pytest.raises(ValueError):pack_research_bank([page(18),page(20),page(21)],BASE,BUILD,include_draw=True,include_theme=True)


def test_live_system_writer_research_only():
    env={**os.environ,'K6_LIVE_SYSTEM_RESEARCH':'1','K6_SCAN_FFT_PAGE':'0'}
    r=subprocess.run(['sh',str(ROOT/'firmware/k6-aura/build-fd6818b.sh')],env=env,capture_output=True,text=True)
    assert r.returncode==2 and 'Live system provisioning requires research-only' in r.stderr
    r=subprocess.run([sys.executable,str(ROOT/'tools/k6_pack_build.py'),'base'],env=env,capture_output=True,text=True)
    assert r.returncode!=0 and 'FFT system page is link-test-only' in r.stderr
