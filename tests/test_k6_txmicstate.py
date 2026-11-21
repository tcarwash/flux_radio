"""API-26 MICIN state probe: default RX-only, short attended RF state test."""
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from modem import k6mod

BASE=ROOT/"c/k6/mod/txmicstate.c"
ARMED=ROOT/"c/k6/mod/txmicstate_lab.c"

@pytest.mark.parametrize("src,limit",[(BASE,700),(ARMED,1200)])
def test_both_probe_variants_compile_level26(src,limit):
    code,entry=k6mod.build(str(src))
    assert k6mod.source_level(str(src))==26
    assert entry==0
    assert 0<len(code)<limit

def test_default_probe_never_transmits():
    s=BASE.read_text()
    assert "MICIN_STATE_TX 0" in s
    assert "#if !MICIN_STATE_TX" in s
    assert s.index("#if !MICIN_STATE_TX")<s.index("a->tx_on(300)")
    assert s.index("return 1;")<s.index("a->tx_on(300)")
    assert "a->micin_tx(1)!=-1" in s

def test_bench_variant_is_explicitly_armed_and_includes_common_guards():
    s=ARMED.read_text()
    assert "MICIN_STATE_TX 1" in s
    assert "MICIN_STATE_BENCH_ACK 1" in s
    assert 'include "txmicstate.c"' in s
    common=BASE.read_text()
    for condition in ("a->rx_hz()!=TARGET_HZ","a->key_down()",
                      "a->tx_on(300)","a->tx_pa(0)","a->micin_tx(1)",
                      "a->micin_tx(0)","a->tx_off()",
                      "a->fd_read(0x36)&0x0080u",
                      "a->fd_read(REG_FILTER)!=filter"):
        assert condition in common

def test_missing_ack_fails_compilation(tmp_path):
    src=tmp_path/"unacknowledged.c"
    src.write_text(f'#define MICIN_STATE_TX 1\n#include "{BASE}"\n')
    with pytest.raises(Exception):
        k6mod.build(str(src))

def test_no_permanent_or_unsafe_register_writes():
    common=BASE.read_text()
    assert "fl_prog" not in common and "fl_erase" not in common
    assert "fd_write(0x30" not in common
    assert "fd_write(0x36" not in common
    assert "fd_write(0x7E" not in common
    assert "300)!=0" in common  # short bounded TX
