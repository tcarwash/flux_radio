"""Unicorn gate for compiled armed whisper8_probe.c (Cortex-M0).

Synthetic FFT tests do NOT satisfy physical qualification. This gate runs
the COMPILED module and observes FD6818B registers, timers, abort and
complete restore. BLOCKED until green; hardware promotion is refused.
"""
import os
import shutil
import sys
import tempfile

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "c", "k6", "mod", "whisper8_probe.c")
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

need = pytest.mark.skipif(
    not (shutil.which("clang") and shutil.which("ld.lld")),
    reason="needs clang and ld.lld",
)
unicorn = pytest.importorskip("unicorn", reason="needs unicorn")

from test_k6_i2s import START, k6_clock  # noqa: E402
from test_k6_i2s import run as run_k6  # noqa: E402

RX_HZ = 433500000
START_W8 = {**START, 0x00: 0x4829, 0x70: 0x1234, 0x71: 0x5678,
            0x51: 0x0000, 0x40: 0x3516}

ARM_DEFS = {"W8_BENCH_ENABLE": 1, "W8_RF_ENABLE": 1,
            "W8_DUMMY_LOAD_ACK": 1, "W8_WATCHDOG_ACK": 1}


def build_armed():
    """Compile SRC with armed -D flags via a wrapper (k6mod.build takes no defs).

    Returns the real (code, entry): the caller passes entry to the emulator
    and never guesses 0 (K6_MODULE_NAME may offset k6_main to 16).
    """
    from modem import k6mod
    with tempfile.TemporaryDirectory() as d:
        w = os.path.join(d, "w.c")
        with open(w, "w") as f:
            for k in sorted(ARM_DEFS):
                f.write(f"#define {k} {ARM_DEFS[k]}\n")
            f.write(f'#include "{SRC}"\n')
        code, entry = k6mod.build(w)
    assert isinstance(entry, int) and entry >= 0 and not entry & 1, entry
    return code, entry


def run_armed(**kw):
    code, entry = build_armed()
    assert isinstance(entry, int) and entry >= 0
    mmio, rcc, tim = k6_clock()
    kw.setdefault("rx_hz", RX_HZ)
    kw.setdefault("level", 15)
    out = run_k6(START_W8, src=SRC, code=(code, entry), tx={},
                 mmio=mmio, **kw)
    assert rcc[0x18] == 0 and not tim.get(0x00, 0) & 1, (rcc, tim)
    return out


@need
def test_compiled_armed_completes_and_restores():
    tx = {}
    code, entry = build_armed()
    assert isinstance(entry, int)
    mmio, rcc, tim = k6_clock()
    ret, said, regs, writes = run_k6(START_W8, src=SRC, code=(code, entry),
                                    tx=tx, mmio=mmio, rx_hz=RX_HZ, level=15)
    assert rcc[0x18] == 0 and not tim.get(0x00, 0) & 1
    log = tx["log"]
    assert log[0][0] == "tx_on" and log[-1][0] == "tx_off"
    asked = log[0][1]
    assert 0 < asked <= 1800, asked
    assert (log[-1][2] - log[0][2]) / 1000 <= 1900
    assert ret == 32, (ret, said)
    assert regs.get(0x70) == 0x1234 and regs.get(0x71) == 0x5678
    assert regs.get(0x51) == 0 and regs.get(0x40) == 0x3516
    keyed = [(r, v) for r, v, us in tx.get("w", [])
             if log[0][2] <= us <= log[-1][2]]
    assert {r for r, _ in keyed} <= {0x70, 0x71}, keyed


@need
def test_abort_paths_key_down_busy_wrong_freq_refused():
    code, entry = build_armed()
    mmio, rcc, tim = k6_clock()
    tx = {}
    ret, *_ = run_k6({**START_W8, 0x67: (174 - 40) << 1},
                     src=SRC, code=(code, entry), tx=tx, mmio=mmio,
                     rx_hz=RX_HZ, level=15)
    assert ret < 0 and "log" not in tx
    tx = {}
    ret, *_ = run_k6(START_W8, src=SRC, code=(code, entry), tx=tx,
                     mmio=mmio, rx_hz=440850000, level=15)
    assert ret < 0 and "log" not in tx
    tx = {"on_ret": -1}
    ret, _, regs, _ = run_k6(START_W8, src=SRC, code=(code, entry),
                             tx=tx, mmio=mmio, rx_hz=RX_HZ, level=15)
    assert ret < 0 and [n for n, *_ in tx["log"]] == ["tx_on"]
    dead = 1_500_000
    tx2 = {"dead_us": dead}
    ret, _, regs2, _ = run_k6(START_W8, src=SRC, code=(code, entry),
                              tx=tx2, mmio=mmio, rx_hz=RX_HZ, level=15)
    assert tx2["log"][-1][0] == "tx_off"
    assert tx2["log"][-1][2] <= 1900_000 + 200_000
