"""Bench-only GP0 PGA memory layout: hard source / actual ARM ELF gates."""
from pathlib import Path
import os
import subprocess
import pytest

from tools.k6_ram0_audit import audit

ROOT=Path(__file__).resolve().parents[1]
BUILD=(ROOT/"firmware/k6-aura/build-fd6818b.sh").read_text()
OVERLAY=(ROOT/"firmware/k6-aura/apply-gp0-pga-compact-arena.py").read_text()


def test_layout_explicit_opt_in_and_requires_validated_gp0_pga():
    assert 'K6_GP0_PGA_COMPACT_ARENA:-0' in BUILD
    assert '[ "${K6_SOTTO_GP0_PGA_SWEEP:-0}" = 1 ]' in BUILD
    assert '[ "${K6_RAM0:-0}" = 1 ]' in BUILD
    assert '[ "${K6_SOTTO_MIC:-0}" = 1 ]' in BUILD
    assert 'python3 "$HERE/apply-gp0-pga-compact-arena.py"' in BUILD
    assert '--cfg k6_gp0_pga_compact_arena' in BUILD
    assert 'RAM0_AUDIT_MODE=gp0-pga' in BUILD
    assert 'Compact GP0 PGA arena requires experimental PGA host' in BUILD


def test_compact_arena_retains_original_default_and_only_moves_uart_ring():
    assert 'pub const ARENA_BYTES: usize = 14976;' in OVERLAY
    assert 'pub const ARENA_BYTES: usize = 12800;' in OVERLAY
    assert 'not(k6_gp0_pga_compact_arena)' in OVERLAY
    assert 'k6_gp0_pga_compact_arena' in OVERLAY
    assert 'src/hal/arena.rs' in OVERLAY and 'src/hal/uart.rs' in OVERLAY
    assert 'static RX_RING:' in OVERLAY
    assert 'RX_RING' in OVERLAY
    assert 'Refusing ambiguous compact PGA overlay' in OVERLAY
    assert 'APP_SLOT' not in OVERLAY
    assert 'src/app/pager.rs' not in OVERLAY


def test_ram0_audit_hard_requires_4k_stack_256b_free_and_12800_arena():
    txt=(ROOT/"tools/k6_ram0_audit.py").read_text()
    assert "mode=='gp0-pga'" in txt
    assert 'ring_addr>=0x20001028' in txt
    assert "assert 0x20001000-hi >= 256" in txt
    # Retain the original 4096B compact-PGA floor even as other Sotto
    # profiles gain a stricter opt-in minimum; check actual policy function.
    from tools.k6_ram0_audit import minimum_stack_floor
    assert minimum_stack_floor('gp0-pga',12800)==4096
    assert minimum_stack_floor('1',14976)==2780
    assert minimum_stack_floor('1',14976,4096)==4096
    assert "allowed = ((12800,)" in txt


def test_bash_builder_syntax():
    subprocess.run(["bash","-n",str(ROOT/"firmware/k6-aura/build-fd6818b.sh")],
                   check=True,capture_output=True,timeout=5)


def test_pga_compact_linked_elf_when_explicitly_supplied():
    elf=os.environ.get("K6_GP0_PGA_COMPACT_ELF")
    if not elf:
        pytest.skip("Set K6_GP0_PGA_COMPACT_ELF to test the actual linked ARM image")
    result=audit(elf,mode="gp0-pga")
    assert result["arena_bytes"]==12800
    assert result["ram0_free"]>=256
    assert result["stack_reservation"]>=4096
