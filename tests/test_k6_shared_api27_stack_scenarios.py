"""Deterministic stack watermark contract; full emulator run is manual."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from k6_shared_api27_stack_scenarios import measure


class FakeUC:
    def __init__(self, memory):
        self.memory = memory

    def mem_read(self, start, count):
        assert start == 0x20004000 and count == len(self.memory)
        return self.memory


class FakeBoard:
    def __init__(self, memory, *, fault=None, powered_off=False):
        self.uc = FakeUC(memory)
        self.cycles = 96000 * 250
        self.fault = fault
        self.powered_off = powered_off
        self.uart_rx = []
        self.uart_tx = b""


def test_paint_reports_untouched_floor_as_free():
    # 2,676 painted bytes out of 5,244 reserved; remaining bytes touched.
    memory = b"\xa5" * 2676 + b"\x00" * 2568
    result = measure(FakeBoard(memory), 0x20004000, 0x20004000+5244, "test")
    assert result["stack_painted_bytes"] == 2676
    assert result["stack_used_highwater_bytes"] == 2568
    assert result["virtual_ms"] == 250
    assert result["fault"] is None


@pytest.mark.parametrize("memory,fault,off", [
    (b"\xa5"*508 + b"\x00"*4736, None, False),
    (b"\xa5"*2676 + b"\x00"*2568, "HardFault", False),
    (b"\xa5"*2676 + b"\x00"*2568, None, True),
])
def test_unsafe_stack_or_fault_refused(memory, fault, off):
    with pytest.raises(RuntimeError):
        measure(FakeBoard(memory, fault=fault, powered_off=off),
                0x20004000, 0x20004000+5244, "test")
