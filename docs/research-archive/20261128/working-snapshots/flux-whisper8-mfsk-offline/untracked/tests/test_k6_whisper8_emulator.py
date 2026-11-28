"""Execute the compiled Whisper8 Cortex-M0 module under Unicorn (no radio).

Models API3's guarded PA, 1.8s TX lease, RFIC registers and timer service.
The simulation is intentionally not a silicon timing or RF validation.
"""
from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field
from pathlib import Path

import pytest
import unicorn as U
from unicorn import arm_const as A

from modem import k6mod
from test_k6_whisper8 import w

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "c/k6/mod/whisper8_probe.c"
ARMED_FLAGS = [
    "-DW8_BENCH_ENABLE=1",
    "-DW8_RF_ENABLE=1",
    "-DW8_DUMMY_LOAD_ACK=1",
    "-DW8_WATCHDOG_ACK=1",
]
CALLS = (
    "say", "ticks", "fd_read", "fd_write", "delay_us", "tune", "rx_hz", "ms",
    "key_down", "scratch", "tx_on", "tx_off", "tx_pa",
)
RAM = 0x20000000


@dataclass
class Bench:
    chip: int = 0x4829
    hz: int = 433_500_000
    rssi: int = 0
    key_at_ms: int | None = None
    fail_pa: bool = False
    fail_tx: bool = False
    fail_tone: int | None = None
    delay_extra_us: int = 0
    spi_us: int = 117
    now: int = 0
    on: bool = False
    pa: bool = False
    tx_start_us: int | None = None
    lease_ms: int = 0
    watchdog_fired: bool = False
    calls: list[tuple[int, str, int, int]] = field(default_factory=list)
    said: list[str] = field(default_factory=list)
    regs: dict[int, int] = field(default_factory=lambda: {
        0x40: 0x3516, 0x51: 0, 0x70: 0xA124, 0x71: 12123, 0x67: 0,
    })
    tone_writes: int = 0

    def watchdog(self):
        if self.on and self.tx_start_us is not None and self.now - self.tx_start_us >= self.lease_ms * 1000:
            self.on = False
            self.pa = False
            self.watchdog_fired = True

    def dispatch(self, uc, call, r0, r1):
        self.watchdog()
        self.calls.append((self.now, call, r0, r1))
        if call == "say":
            self.said.append(bytes(uc.mem_read(r0, 64)).split(b"\0")[0].decode())
            self.now += 5000
        elif call == "ticks":
            return self.now // 100
        elif call == "fd_read":
            self.now += self.spi_us
            return self.chip if r0 == 0 else self.regs.get(r0, 0)
        elif call == "fd_write":
            self.now += self.spi_us
            if not self.on:
                return -1
            if r0 == 0x71 and self.pa:
                index = self.tone_writes
                self.tone_writes += 1
                if index == self.fail_tone:
                    return -1
            self.regs[r0] = r1 & 0xFFFF
        elif call == "delay_us":
            self.now += r0 + self.delay_extra_us
        elif call == "tune":
            raise AssertionError("Whisper8 must not tune")
        elif call == "rx_hz":
            return self.hz
        elif call == "ms":
            return self.now // 1000
        elif call == "key_down":
            self.now += 60
            return int(self.key_at_ms is not None and self.now >= self.key_at_ms * 1000)
        elif call == "scratch":
            return RAM + 0xC000
        elif call == "tx_on":
            if self.fail_tx or self.on or r0 > 1800:
                return -1
            self.on = True
            self.lease_ms = r0
            self.tx_start_us = self.now
        elif call == "tx_off":
            self.on = False
            self.pa = False
        elif call == "tx_pa":
            if not self.on or (self.fail_pa and r0 == 1):
                return -1
            self.pa = bool(r0)
        else:
            raise AssertionError(f"unrecognized stub {call}")
        return 0

    def restore_ok(self, original):
        return (
            not self.pa and not self.on
            and all(self.regs[r] == value for r, value in original.items())
        )

    def transmitted_words(self):
        # Observe register writes while PA really was keyed and active.
        pa = False
        words = []
        for us, call, r0, r1 in self.calls:
            if call == "tx_pa":
                pa = bool(r0)
            elif call == "tx_off":
                pa = False
            elif call == "fd_write" and r0 == 0x71 and pa:
                words.append((us, r1))
        return words


def execute(code: bytes, entry: int, bench: Bench):
    mu = U.Uc(U.UC_ARCH_ARM, U.UC_MODE_THUMB | U.UC_MODE_MCLASS)
    mu.ctl_set_cpu_model(A.UC_CPU_ARM_CORTEX_M0)
    mu.mem_map(RAM, 0x20000)
    base, api, stubs, stop, stack = RAM + 0x1000, RAM + 0x9000, RAM + 0xA000, RAM + 0xB000, RAM + 0x8000
    mu.mem_write(base, code)
    for i in range(len(CALLS)):
        mu.mem_write(stubs + 16 * i, b"\x70\x47")  # Thumb bx lr
    mu.mem_write(stop, b"\x00\xbf" * 4)
    mu.mem_write(api, struct.pack("<HH", 1, 3) +
                 b"".join(struct.pack("<I", stubs + 16 * i | 1) for i in range(len(CALLS))))

    def stub(uc, addr, size, _):
        idx = (addr - stubs) // 16
        result = bench.dispatch(
            uc, CALLS[idx],
            uc.reg_read(A.UC_ARM_REG_R0),
            uc.reg_read(A.UC_ARM_REG_R1),
        )
        uc.reg_write(A.UC_ARM_REG_R0, result & 0xFFFFFFFF)

    mu.hook_add(U.UC_HOOK_CODE, stub, begin=stubs, end=stubs + 16 * len(CALLS))
    mu.reg_write(A.UC_ARM_REG_R0, api)
    mu.reg_write(A.UC_ARM_REG_SP, stack)
    mu.reg_write(A.UC_ARM_REG_LR, stop | 1)
    mu.emu_start(base + entry | 1, stop, count=3_000_000)
    result = mu.reg_read(A.UC_ARM_REG_R0)
    return result if result < 0x80000000 else result - 0x100000000


@pytest.fixture(scope="module")
def binaries():
    armed, armed_entry = k6mod.build(str(SOURCE), cflags=k6mod.CFLAGS + ARMED_FLAGS)
    inert, inert_entry = k6mod.build(str(SOURCE))
    assert len(armed) < 4096
    assert len(inert) < 4096
    return (armed, armed_entry), (inert, inert_entry)


def test_compiled_armed_module_exact_symbols_timing_and_restore(binaries):
    (code, entry), _ = binaries
    bench = Bench()
    original = bench.regs.copy()
    assert execute(code, entry, bench) == 32
    assert bench.restore_ok(original)
    assert bench.tx_start_us is not None
    assert bench.lease_ms == 1800
    assert not bench.watchdog_fired
    sent = bench.transmitted_words()
    assert [v for _, v in sent] == [w.reg71_word(w.TONES_HZ[s]) for s in w.FIXTURE]
    assert len(sent) == 32
    gaps = [sent[i+1][0] - sent[i][0] for i in range(31)]
    assert all(31000 <= gap <= 33000 for gap in gaps), gaps
    assert bench.now - bench.tx_start_us < 1800 * 1000
    assert any("complete" in s for s in bench.said)
    print("COMPILED", len(code), "bytes SHA256", hashlib.sha256(code).hexdigest(),
          "TX duration", round((bench.now - bench.tx_start_us) / 1000), "ms",
          "tone period", (min(gaps), max(gaps)), "us")


def test_inert_compiled_module_does_not_key(binaries):
    _, (code, entry) = binaries
    bench = Bench()
    original = bench.regs.copy()
    assert execute(code, entry, bench) == -9
    assert bench.restore_ok(original)
    assert not any(name in ("tx_on", "tx_pa", "fd_write") for _, name, _, _ in bench.calls)


@pytest.mark.parametrize("setup,expected", [
    ({"chip": 0x4819}, -3),
    ({"hz": 144_390_000}, -2),
    ({"rssi": 0}, 32),
    ({"key_at_ms": 0}, -2),
    ({"fail_tx": True}, -5),
])
def test_compiled_preflight_and_tx_refusal(binaries, setup, expected):
    (code, entry), _ = binaries
    bench = Bench(**setup)
    bench.regs[0x67] = bench.rssi
    original = bench.regs.copy()
    assert execute(code, entry, bench) == expected
    assert bench.restore_ok(original)
    if expected != 32:
        assert not bench.transmitted_words()


def test_compiled_busy_channel_refuses_before_keying(binaries):
    (code, entry), _ = binaries
    bench = Bench()
    bench.regs[0x67] = 200  # KM_RSSI_DBM=-74, above -90 threshold
    original = bench.regs.copy()
    assert execute(code, entry, bench) == -7
    assert bench.restore_ok(original)
    assert not any(name == "tx_on" for _, name, _, _ in bench.calls)


@pytest.mark.parametrize("setup", [
    {"fail_pa": True},
    {"fail_tone": 5},
    {"key_at_ms": 480},
    {"delay_extra_us": 4000},
])
def test_compiled_faults_abort_and_restore(binaries, setup):
    (code, entry), _ = binaries
    bench = Bench(**setup)
    original = bench.regs.copy()
    result = execute(code, entry, bench)
    assert result != 32, (setup, result)
    assert bench.restore_ok(original), (setup, bench.regs)
    assert not bench.watchdog_fired, setup
    assert any(name == "tx_off" for _, name, _, _ in bench.calls)
    assert len(bench.transmitted_words()) < 32


def test_compiled_bad_register_baseline_restores_without_pa_on(binaries):
    (code, entry), _ = binaries
    bench = Bench()
    bench.regs[0x40] = 0x3517
    original = bench.regs.copy()
    assert execute(code, entry, bench) == -13
    assert bench.restore_ok(original)
    assert not any(name == "tx_pa" and r0 == 1 for _, name, r0, _ in bench.calls)


@pytest.mark.parametrize("spi_us", [20, 117, 350, 800])
def test_compiled_slow_spi_cadence_and_watchdog_margin(binaries, spi_us):
    (code, entry), _ = binaries
    bench = Bench(spi_us=spi_us)
    original = bench.regs.copy()
    assert execute(code, entry, bench) == 32
    assert bench.restore_ok(original)
    assert not bench.watchdog_fired
    stamps = [t for t, _ in bench.transmitted_words()]
    assert all(31000 <= b - a <= 33000 for a, b in zip(stamps, stamps[1:]))
    assert bench.now - bench.tx_start_us < 1800000


def test_compiled_register_trace_to_synthetic_iq_public_sync_and_holdout(binaries):
    """Not silicon: the compiled Thumb trace, rather than host fixture IDs,
    drives a synthesized FM carrier and the separate SDR-IQ acquisition scorer.
    """
    import sys
    import numpy as np
    sys.path.insert(0, str(ROOT / "tools"))
    import k6_whisper8_iq as receiver

    (code, entry), _ = binaries
    bench = Bench()
    assert execute(code, entry, bench) == 32
    trace = bench.transmitted_words()
    first = trace[0][0]
    pa_off = next(t for t, name, arg, _ in bench.calls
                  if name == "tx_pa" and arg == 0 and t > trace[-1][0])
    pad = 256
    samples = pad + int(round((pa_off - first) * 8000 / 1000000)) + 256
    wave = np.zeros(samples, dtype=np.float64)
    phase = 0.0
    for i, (stamp, reg_word) in enumerate(trace):
        end = trace[i + 1][0] if i + 1 < len(trace) else pa_off
        a = pad + int(round((stamp - first) * 8000 / 1000000))
        b = pad + int(round((end - first) * 8000 / 1000000))
        hz = reg_word * 100000 / 1032444  # invert the actual register quantization
        j = np.arange(max(0, b-a), dtype=np.float64)
        wave[a:b] = np.sin(phase + 2 * np.pi * hz * j / 8000)
        phase += 2 * np.pi * hz * len(j) / 8000
        phase = phase % (2*np.pi)

    rf_fs = 1_024_000
    pcm = np.repeat(wave, rf_fs // 8000)
    rf_phase = np.cumsum((2 * np.pi / rf_fs) * (-250000 + 800 * pcm))
    iq = np.exp(1j * rf_phase).astype(np.complex64)
    result = receiver.score_fixture(receiver.iq_to_discriminator_audio(iq))
    assert result["verdict"] == "PASS", result
    assert result["first_public_sync_candidate"]["holdout_errors"] == 0
