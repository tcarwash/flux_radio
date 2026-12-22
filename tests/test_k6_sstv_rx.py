"""Robot 36 receive in FLUX TNC, OFFLINE. The receiver core (robot36_rx.h) built for this
machine, and the compiled module on an emulated Cortex-M0, both fed by the FD6818B front-end
model (sim/k6if: FM, channel filter, one-bit IF on GP0). No radio, serial port or RF; the model's
C/N0 is not a sensitivity in dBm. SPDX-License-Identifier: MIT"""
import ctypes as C
import functools
import os
import subprocess

import numpy as np
import pytest

pytest.importorskip("scipy")
pytest.importorskip("PIL")
from test_k6_fluxtnc_unicorn import need_clang  # noqa: E402
from test_k6_sstv import DMA_HZ, ROOT, Radio, picture_rows  # noqa: E402
import k6_kiss_tnc as tnc  # noqa: E402
import k6_sstv  # noqa: E402
from sim.k6if import frontend  # noqa: E402

FS = 48000
IF_HZ = 8463.54                  # measured on a B-chip K6, docs/k6-fd6818b-refcal.md
CORE = """
#include <string.h>
#include "robot36_rx.h"
static r36rx_t r;
void start(unsigned g) { memset(&r, 0, sizeof r); r36rx_init(&r, g); }
int feed(const signed char *c, int n, unsigned char *out, unsigned char *ends) {
  int k = 0;
  while (n--) {
    r36rx_count(&r, *c++);
    if (r.ev & R36RX_ROW) {
      out[481 * k] = r.done;
      memcpy(out + 481 * k++ + 1, r.row[r.w ^ 1], 480);
    }
    if (r.ev & R36RX_START) ends[0]++;
    if (r.ev & R36RX_END) { ends[1]++; ends[2] = r.good; }
    r.ev = 0;
  }
  return k;
}
"""


@functools.cache
def card_rows():
    return k6_sstv.encode(k6_sstv.card("AG7SU"))


def tone(rows, lines=range(240), header=True, line_us=150_000):
    """the picture's audio frequency at FS"""
    f, d = [], []
    if header:
        f = [1900, 1200, 1900, 1200, 1300, 1300, 1300, 1100, 1300, 1300, 1300, 1100, 1200]
        d = [.3, .01, .3] + [.03] * 10
    for r in lines:
        level = 1500 + np.frombuffer(rows[r], np.uint8) * (800 / 255)
        f += [1200, 1500, *level[:320], 2300 if r & 1 else 1500, 1900, *level[320:]]
        d += [v * line_us / 150_000 for v in [.009, .003] + [275e-6] * 320 + [.0045, .0015]
              + [275e-6] * 160]
    end = np.cumsum(d)
    return np.array(f)[np.searchsorted(end, np.arange(int(end[-1] * FS)) / FS, side="right")]


def on_air(hz, cn0=None, before=.2, after=.3, dev=3000, off=0, L=64):
    audio = np.concatenate([np.zeros(int(before * FS)),
                            np.sin(2 * np.pi * np.cumsum(hz) / FS), np.zeros(int(after * FS))])
    z = np.exp(2j * np.pi * np.cumsum(audio * dev + off) / FS)
    return np.ascontiguousarray(
        frontend.receive(z, FS, cn0, L=L, fdma=DMA_HZ, fif=IF_HZ).astype(np.int8))


@pytest.fixture(scope="module")
def core(tmp_path_factory):
    d = tmp_path_factory.mktemp("sstv")
    (d / "core.c").write_text(CORE)
    subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                    "-I" + os.path.join(ROOT, "c", "k6", "mod"),
                    str(d / "core.c"), "-o", str(d / "core.so")], check=True)
    lib = C.CDLL(str(d / "core.so"))

    def run(counts, rate_error=0):
        lib.start(C.c_uint(round(384e6 / DMA_HZ * 4096 * (1 + rate_error))))
        out, ends = C.create_string_buffer(481 * 300), C.create_string_buffer(3)
        n = lib.feed(counts.ctypes.data_as(C.c_void_p), len(counts), out, ends)
        got = np.frombuffer(out.raw, np.uint8)[:481 * n].reshape(n, 481)
        return got[:, 0], got[:, 1:].astype(int), tuple(ends.raw)
    return run


def error(got, rows, lines):
    want = np.array([np.frombuffer(rows[r], np.uint8) for r in lines]).astype(int)
    return np.abs(got - want)


@pytest.mark.parametrize("cn0,kw,limit", [
    (None, {}, 7), (None, {"off": 700, "dev": 4500}, 7), (60, {}, 9), (53, {}, 18)])
def test_whole_picture(core, cn0, kw, limit):
    n, got, ends = core(on_air(tone(card_rows()), cn0, **kw))
    assert ends == (1, 1, 240) and n.tolist() == list(range(240))
    assert error(got, card_rows(), n).mean() < limit


def test_a_sender_with_a_slow_clock_does_not_slant(core):
    """200 ppm and a rate measured 100 ppm wrong: 11 ms over the picture if nothing followed it"""
    n, got, _ = core(on_air(tone(card_rows(), line_us=150_030)), rate_error=1e-4)
    assert n.tolist() == list(range(240))
    assert error(got[200:], card_rows(), range(200, 240)).mean() < 7


def test_joined_late_on_a_blue_line_keeps_the_colors(core):
    lines = range(101, 140)
    n, got, ends = core(on_air(tone(card_rows(), lines, header=False), after=2.2))
    assert ends[:2] == (1, 1)
    keep = [i for i, r in enumerate(n) if r < ends[2]]
    first = 139 - len(keep)                      # no sync follows the last one, so it isn't kept
    assert n[0] == 1 and first in (101, 103)
    assert error(got[keep], card_rows(), range(first, first + len(keep))).mean() < 9


def test_other_signals_start_nothing(core):
    t = np.arange(12 * FS) / FS
    voice = 1000 + 700 * np.sin(2 * np.pi * 3.1 * t) * np.sin(2 * np.pi * .7 * t)
    martin = np.where(t % .4464 < .00486, 1200, 1500 + 400 * (1 + np.sin(2 * np.pi * 9 * t)))
    for name, hz in (("voice", voice), ("martin", martin), ("tone", np.full(len(t), 1200))):
        assert core(on_air(hz, 60))[2] == (0, 0, 0), name
    assert core(on_air(np.zeros(12 * FS), 30))[2] == (0, 0, 0)


class Listener:
    """the computer: SET mode 2, CAPS, whatever `later` adds {row heard: bytes}, and STOP when
    a picture ends"""

    def __init__(self, later=None, pictures=1):
        self.receiver, self.decoder, self.later = k6_sstv.Receiver(), tnc.KISSDecoder(), later or {}
        self.replies, self.pictures, self.want = [], [], pictures

    def __call__(self, data):
        self.replies += [f for f in map(tnc.decode_control, self.decoder.feed(data)) if f]
        self.pictures += self.receiver.feed(data)
        out = self.later.pop(self.receiver.line, b"")
        if self.want and len(self.pictures) >= self.want:
            self.want = 0
            out += tnc.control(tnc.STOP)
        return out


def listen(air, later=None, setup=None, **kw):
    host = Listener(later)
    radio = Radio("fluxtnc", 14, host, air=air, **kw)
    if setup:
        setup(radio)
    radio.send(tnc.control(tnc.SET, b"\x02\x00") + tnc.control(tnc.CAPS))
    return host, radio, radio.run()


@functools.cache
def short_air():
    """noisy lines with KISS's own bytes in them, then an empty channel"""
    lines = range(70, 94)
    bits = on_air(tone(picture_rows(), lines, header=False), before=.1, after=2.4, L=0)
    return lines, (bits.view(np.uint8) & 1) * np.uint8(2)


def caps(host):
    return next(r["payload"] for r in host.replies if r["op"] == tnc.CAPS)


@need_clang
def test_module_gives_the_host_every_row():
    lines, air = short_air()
    host, radio, ret = listen(air)
    assert ret == 0 and caps(host) == b"\xe1\x01\xe1\x01"
    (rows, whole, missed), = host.pictures
    assert not whole and len(rows) == len(lines) - 1 and sorted(rows) == list(range(len(rows)))
    got = np.array([np.frombuffer(rows[r], np.uint8) for r in sorted(rows)]).astype(int)
    smooth = slice(0, 9)                         # lines 71-79: a plain ramp, no color
    want = np.array([np.frombuffer(r, np.uint8) for r in picture_rows()[71:94]]).astype(int)
    for offset in (0, -1):                       # the first line's own sync is the first heard
        w = np.array([np.frombuffer(r, np.uint8) for r in picture_rows()[71 + offset:94 + offset]])
        if np.abs(got[smooth, 5:315] - w[smooth, 5:315].astype(int)).mean() < 8:
            want = w.astype(int)
    assert np.abs(got[smooth, 5:315] - want[smooth, 5:315]).mean() < 8
    assert np.corrcoef(got[12:, 165:315].ravel(), want[12:, 165:315].ravel())[0, 1] > .5
    assert radio.log == [] and radio.fd == [] and radio.stack_used() < 600
    k6_sstv.decode(rows)


@need_clang
def test_a_picture_to_send_waits_for_the_one_coming_in():
    sender = k6_sstv.Sender(card_rows())
    host, radio, ret = listen(short_air()[1], later={5: sender.start()})
    refused = [r for r in host.replies if r["op"] == 0]
    assert [r["status"] for r in refused] == [4] and radio.log == [] and ret == 0
    assert len(host.pictures[0][0]) >= 20
    with pytest.raises(tnc.ProtocolError, match="busy"):
        sender.feed(tnc.kiss_frame(6, b"FX\x01\x80\x04\x02\x00"))


@need_clang
def test_listens_again_after_half_a_picture_to_send():
    """three rows and silence: the memory goes back to the receiver"""
    lines, air = short_air()
    rows = b"".join(tnc.kiss_frame(0, bytes([r]) + card_rows()[r]) for r in range(3))
    host, radio, ret = listen(air, later={None: rows})
    assert ret == 0 and radio.log == [] and len(host.pictures) == 1
    assert len(radio.tunes) == 4                 # set up and put back, twice


@need_clang
def test_without_the_input_it_still_sends():
    def taken(radio):
        radio.pb1 = 2 << 2                       # PB1 is some peripheral's pin
    host, radio, ret = listen(None, setup=taken, press=[(1e6, 1.2e6, "X")])
    assert ret == -2 and caps(host) == b"\x00\x00\xe1\x01" and radio.tunes == []


@need_clang
def test_cpu_time_and_overruns():
    """Cortex-M0 cycles, counted from the instructions, against the DMA's 64 samples a count"""
    from unicorn import UC_HOOK_CODE
    from unicorn import arm_const as A
    count = [0, 0]

    def step(uc, addr, size, radio):
        if radio.dma.get(8) and radio.us > 450_000:
            op = int.from_bytes(uc.mem_read(addr, 2), "little")
            # loads, stores 2; taken branches and calls about 3 (all are counted as taken)
            count[0] += 2 if 0x4800 <= op < 0xA000 else 3 if op >> 12 in (0xD, 0xE, 0xF) else 1
            if op >> 9 in (0x5A, 0x5E):          # push and pop: one more a register
                count[0] += 1 + bin(op & 0x1FF).count("1")

    lines, air = short_air()
    start = int(.35 * DMA_HZ)
    host = Listener()
    radio = Radio("fluxtnc", 14, host, air=air[start:start + int(.4 * DMA_HZ)],
                  press=[(5.5e5, 6.5e5, "X")], look_us=50)
    radio.mu.hook_add(UC_HOOK_CODE, step, radio, begin=0x20001000, end=0x20003000)
    radio.send(tnc.control(tnc.SET, b"\x02\x00"))
    assert radio.run() == -2
    seconds = (5.5e5 - 4.5e5) / 1e6
    load = count[0] / (seconds * 96e6)
    print(f"CPU load {load:.2f}")
    assert .1 < load < .6                        # the bus the DMA shares costs some more
