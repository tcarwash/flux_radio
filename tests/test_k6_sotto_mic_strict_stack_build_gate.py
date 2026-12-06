"""Sotto + GP0 must not accidentally ship a 3KiB main stack image."""
from pathlib import Path
import pytest
from tools import k6_ram0_audit as audit

ROOT=Path(__file__).resolve().parents[1]


def fake_elf(stack_reserve:int):
    # Construct a consistent ARM memory layout with source-sized arena.
    # An on-radio candidate with 3,172B can fit its arena and generic 2,780B
    # floor but is unacceptable for ongoing GP0/codec ISR qualification.
    top=0x20005ff0
    end=top-stack_reserve
    base=0x200014d0 if stack_reserve>=4096 else 0x200017d8
    arena_bytes=14976
    assert base+arena_bytes<=end
    def row(a,n,name):return f'{a:08x} {n:08x} b voice::{name}'
    return '\n'.join((
        row(0x20000100,0,'__sram0'),
        row(0x20000f00,0,'__eram0'),
        row(0x20000100,0x810,'APP_SLOT'),
        row(0x20000910,128,'MOD_SCREEN'),
        row(0x20000ccc,352,'RX_RING'),
        row(base,arena_bytes,'arena5ARENA'),
        row(end,0,'__euninit'),
        row(end,0,'__sheap'),
        row(end,0,'_stack_end'),
        row(top,0,'_stack_start'),
    ))


def test_generic_historical_gate_exposes_why_sotto_needs_new_floor(monkeypatch):
    monkeypatch.setattr(audit.subprocess,'check_output',lambda *a,**kw:fake_elf(3172))
    linked=audit.audit('fake-elf',mode='1')
    assert linked['arena_bytes']==14976
    assert linked['stack_reservation']==3172
    assert linked['ram0_free']==256
    with pytest.raises(AssertionError,match='3172 B below 4096 B'):
        audit.audit('fake-elf',mode='1',min_main_stack=4096)


def test_safe_research_stack_passes_strict_gate(monkeypatch):
    # Exact 4,160B stack reserve from the validated compact voice-lab image.
    text=fake_elf(4160)
    monkeypatch.setattr(audit.subprocess,'check_output',lambda *a,**kw:text)
    r=audit.audit('fake-elf',mode='1',min_main_stack=4096)
    assert r['stack_reservation']==4160


@pytest.mark.parametrize('bad',[-1,0,1024,2779,3.14,True,16385])
def test_no_caller_can_lower_or_bypass_stack_floor(bad):
    with pytest.raises(ValueError,match='cannot lower'):
        audit.minimum_stack_floor('1',14976,bad)


def test_normal_inbox_12800_floor_is_unchanged():
    assert audit.minimum_stack_floor('stack',12800)==4096
    assert audit.minimum_stack_floor('1',14976)==2780
    assert audit.minimum_stack_floor('1',14976,4096)==4096
    assert audit.minimum_stack_floor('stack',12800,4096)==4096


def test_link_builder_ties_strict_floor_to_actual_gp0_mic_flag():
    s=(ROOT/'firmware/k6-aura/build-fd6818b.sh').read_text()
    assert '"${K6_SOTTO_MIC:-0}" = 1' in s
    assert '--min-main-stack 4096' in s
    assert 'tools/k6_ram0_audit.py' in s
