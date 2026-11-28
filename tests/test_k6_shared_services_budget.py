"""Read-only linked ELF SRAM gate — conservative and fail-closed."""
from pathlib import Path
import sys
import shutil
import subprocess
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_shared_services_budget as gate


def test_current_reference_356_bytes_refused():
    r=gate.project(356,0)
    assert r['ram0_free_before']==356
    assert r['incremental_bytes']==976
    assert r['ram0_free_projected']==-620
    assert not r['allowed']


def test_existing_packet_bus_still_lacks_minimum_reserve():
    r=gate.project(356,708)
    assert r['incremental_bytes']==268
    assert r['ram0_free_projected']==88
    assert not r['allowed']


def test_safe_headroom_threshold_and_extra_reservation():
    assert gate.project(1232,0)['allowed']
    assert not gate.project(1231,0)['allowed']
    assert gate.project(524,708)['allowed']
    assert not gate.project(523,708)['allowed']
    assert not gate.project(700,0,minimum_free=384)['allowed']


@pytest.mark.parametrize('headroom,owned,reserve',[
    (-1,0,256),(0,-1,256),(0,777,256),(0,0,-1),
    (False,0,256),(400,True,256),(400,0,False),
])
def test_invalid_budget_input_never_approves(headroom,owned,reserve):
    with pytest.raises(ValueError):gate.project(headroom,owned,reserve)


def test_existing_packet_symbol_required_exact_size_and_sram0_placement(monkeypatch):
    def nm(s):
        monkeypatch.setattr(gate.subprocess,'check_output',
                            lambda *args,**kw:s)
        return gate.owned_packet_bytes('synthetic.elf')
    assert nm('')==0
    assert nm('20000400 000002c4 B _RblogK6MB_BUS\n')==708
    assert nm('20001100 000002c4 B _RblogK6MB_BUS\n')==0
    with pytest.raises(ValueError,match='Unexpected'):
        nm('20000400 00000100 B _RblogK6MB_BUS\n')
    with pytest.raises(ValueError,match='Ambiguous'):
        nm('20000400 000002c4 B _fooK6MB_BUS\n20000700 000002c4 B _barK6MB_BUS\n')


def test_inspect_combines_extracted_elf_headroom_without_writes(monkeypatch):
    monkeypatch.setattr(gate,'audit',lambda elf,mode:{'ram0_free':900,'stack_reservation':6000})
    monkeypatch.setattr(gate,'owned_packet_bytes',lambda elf:708)
    r=gate.inspect('/tmp/safe.elf',mode='small')
    assert r['baseline']['ram0_free']==900
    assert r['existing_packet_bytes']==708
    assert r['ram0_free_projected']==632
    assert r['allowed']


def test_c_native_and_cortex_m0_layout_matches_gate_exact_bytes(tmp_path):
    cc=shutil.which('cc')
    clang=shutil.which('clang')
    if not cc or not clang:pytest.skip('C toolchains unavailable')
    source=tmp_path/'layout.c'
    source.write_text('''#include "k6_shared_services.h"\n
_Static_assert(sizeof(k6mb_bus_t)==708, "packet ABI changed");
_Static_assert(sizeof(k6sn_box_t)==240, "notification layout changed");
_Static_assert(sizeof(k6sd_policy_t)==24, "standby policy layout changed");
_Static_assert(sizeof(k6ss_bus_t)==976, "shared layout changed");
int main(void){return 0;}
''')
    for compiler,flags in [(cc,[]),(clang,['--target=thumbv6m-none-eabi',
                                              '-mcpu=cortex-m0','-mthumb',
                                              '-ffreestanding','-fno-builtin'])]:
        subprocess.run([compiler,*flags,'-std=c11','-Wall','-Werror',
                        '-I',str(ROOT/'c/k6/mod'),'-c',str(source),
                        '-o',str(tmp_path/(Path(compiler).name+str(len(flags))+'.o'))],
                       check=True,capture_output=True,timeout=20)
