"""Simulated power-loss matrix for the cable-only memory sector transaction."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import k6_memory_radio as memory
from k6_memories import channel


class FaultCable:
    def __init__(self, cut_at):
        self.bank = bytearray(b'\xff' * memory.BANK)
        self.cut_at = cut_at
        self.count = 0
        self.stage = bytearray(4096)

    def call(self, op, addr=0, data=b''):
        if op == 0x90:
            return memory.CAP
        if op == 0x91:
            return bytes(self.bank[addr * 64:(addr + 1) * 64])
        if op in (0x92, 0x93, 0x94):
            self.count += 1
            if self.count == self.cut_at:
                if op == 0x94:
                    start = addr * 4096
                    self.bank[start:start + 4096] = b'\xff' * 4096
                    self.bank[start:start + 128] = self.stage[:128]
                raise OSError('simulated power loss')
            if op == 0x92:
                self.stage = bytearray(4096)
            elif op == 0x93:
                self.stage[addr * 64:(addr + 1) * 64] = data
            else:
                self.bank[addr * 4096:(addr + 1) * 4096] = self.stage
        return bytes(4)


@pytest.mark.parametrize('cut_at', range(1, 67))
def test_interrupted_sector_stage_or_commit_can_resume(tmp_path, cut_at):
    cable = FaultCable(cut_at)
    original = bytes(cable.bank)
    target, _ = memory.plan(original, [channel('FAULT', 146.52)], 'merge')
    identity = {'port': 'virtual', 'calibration': 'unchanged'}
    with pytest.raises(OSError, match='simulated power loss'):
        memory.write_bank(cable, original, target, tmp_path, identity=identity)
    backup = next(tmp_path.glob('memory-*'))
    assert (backup / 'original.bin').read_bytes() == original
    assert (backup / 'target.bin').read_bytes() == target
    assert json.loads((backup / 'journal.json').read_text())['status'] == 'pending'
    cable.cut_at = None
    memory.write_bank(cable, bytes(cable.bank), target, tmp_path, identity=identity, recovery=backup)
    assert bytes(cable.bank) == target
    assert json.loads((backup / 'journal.json').read_text())['status'] == 'complete'
