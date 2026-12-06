"""Default-off, size-gated live Sotto GP0 PGA opt-in; host-only tests."""
from pathlib import Path
import pytest
from tools.k6_sotto_module import (build,SOTTO_ARENA_BYTES,
    SOTTO_SCRATCH_RESERVE,SOTTO_MODULE_OVERHEAD,
    SOTTO_LIVE_SCRATCH_REQUIRED,SOTTO_MICRO_SCRATCH_SAVED)
ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'c/k6/mod/sotto_gp0_irq_tx.c'

def test_gp0_pga12_is_opt_in_fails_closed_and_restores_on_abort():
    s=SRC.read_text()
    assert '#define SOTTO_GP0_PGA_CODE 0' in s
    assert 'mic_stream(11,0,0)!=0x4750' in s
    assert 'mic_stream(7,0,SOTTO_GP0_PGA_CODE)' in s
    assert 'mic_stream(7,0,0)' in s
    assert s.index('mic_stream(11,0,0)!=0x4750')<s.index('mic_stream(7,0,SOTTO_GP0_PGA_CODE)')
    assert 'mic_stream(1,0,0)' in s and 'tx_off()' in s
    with pytest.raises(ValueError):build(host_resources=True,gp0_irq_tx=True,gp0_pga_code=31)
    with pytest.raises(ValueError):build(host_resources=True,live_tx=True,gp0_pga_code=12)
    with pytest.raises(ValueError):build(host_resources=True,gp0_wiener_fir_tx=True,gp0_pga_code=12)

def test_pga12_module_only_qualifies_with_ram_micro_savings():
    baseline,_=build(host_resources=True,gp0_irq_tx=True)
    with pytest.raises(ValueError,match='scratch'):
        build(host_resources=True,gp0_irq_tx=True,gp0_pga_code=12)
    candidate,_=build(host_resources=True,gp0_irq_tx=True,gp0_pga_code=12,ram_micro=True)
    assert baseline!=candidate
    remaining=SOTTO_ARENA_BYTES-SOTTO_SCRATCH_RESERVE-len(candidate)-SOTTO_MODULE_OVERHEAD
    required=SOTTO_LIVE_SCRATCH_REQUIRED-SOTTO_MICRO_SCRATCH_SAVED
    assert remaining-required>=48
    # Explicitly NOT installable in the current 12,800-byte physical arena.
    assert 12800-SOTTO_SCRATCH_RESERVE-len(candidate)-SOTTO_MODULE_OVERHEAD<required
