"""Robot 36 SSTV from the K6, OFFLINE: the compiled modules (fluxtnc.c mode 2 and sstvid.c) on
an emulated Cortex-M0 with a modelled UART and TIM6, checked by decoding their REG_71 writes
back to a picture. No radio, serial port or RF. SPDX-License-Identifier: MIT"""
import functools
import os
import struct
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE, os.path.join(ROOT, "tools")]
from modem import k6mod  # noqa: E402
import k6_kiss_tnc as tnc  # noqa: E402
import k6_sstv  # noqa: E402
from test_k6_fluxtnc_unicorn import API_NAMES, RAW_BUSY, RAW_IDLE, need_clang  # noqa: E402

pytest.importorskip("PIL")
MOD = os.path.join(ROOT, "c", "k6", "mod")
WPH = 10.32444                   # REG_71 words per Hz
BYTE_US = 1e6 / 11520
RING = 320                       # the firmware's UART receive ring
LEAD_US = 500_000                # R36_LEAD_MS
CALL_US = {"fd_write": 25, "fd_read": 25, "serial_read": 4, "key_poll": 6, "tx_pa": 30,
           "tx_on": 30_000}      # assumed costs, not measured ones; 2 us for the rest
ARENA = 11776
DMA_HZ = 5.49e6
REGS = {0x33: 0x9000, 0x34: 0x5555, 0x43: 0x3028, 0x73: 0x4681}
build = functools.cache(k6mod.build)


class Radio:
    """The module API with a clock. host(bytes) -> bytes is the computer at the other end;
    press is [(from us, to us, 'M' or 'X')]. air: what the DMA reads from PB1 from the moment
    it starts, a byte each 1/DMA_HZ s; then noise, or air again after it (loop)."""

    def __init__(self, name, level, host=None, room=None, rssi=RAW_IDLE, hz=145_500_000,
                 settings=bytes(212), press=(), dead_us=None, air=None, look_us=20):
        u = pytest.importorskip("unicorn")
        from unicorn import arm_const as A
        self.A = A
        code, entry = build(os.path.join(MOD, name + ".c"))
        self.mu = u.Uc(u.UC_ARCH_ARM, u.UC_MODE_THUMB | u.UC_MODE_MCLASS)
        self.mu.ctl_set_cpu_model(A.UC_CPU_ARM_CORTEX_M0)
        ram = 0x20000000
        self.mu.mem_map(ram, 1 << 20)
        self.mu.mem_write(ram + 0x1000, code)
        self.stubs, api, self.stop = ram + 0x9000, ram + 0x8000, ram + 0xFF00
        for i in range(len(API_NAMES)):
            self.mu.mem_write(self.stubs + 16 * i, b"\x70\x47")
        self.mu.mem_write(api, struct.pack("<HH", 1, level) + b"".join(
            struct.pack("<I", self.stubs + 16 * i | 1) for i in range(len(API_NAMES))))
        self.mu.mem_write(self.stop, b"\x00\xbf" * 8)
        # what an 11,776-byte arena leaves: the host keeps 1040 for its LCD stack
        room = room or ARENA - 1040 - 24 - len(code)
        self.scratch, self.room, self.sp0 = ram + 0x40000, room, ram + 0xF000
        self.mu.mem_write(self.sp0 - 2048, b"\xa5" * 2048)
        self.mu.mem_write(self.scratch, b"\xa5" * 0x4000)
        self.host, self.rssi, self.hz, self.settings = host, rssi, hz, settings
        self.press, self.dead_us, self.row = press, dead_us, None
        self.us = self.tim0 = self.wire_free = 0.0
        self.wire, self.wire_at = [], 0          # (arrival us, byte) on its way to the radio
        self.ring, self.lost = bytearray(), 0
        self.fd, self.log, self.said, self.lcd = [], [], [], {}
        self.keyed = False
        self.air = np.random.default_rng(1).integers(0, 2, 1 << 20, np.uint8) * 2 if air is None else air
        self.dma, self.ahb, self.regs = {}, 0x14, dict(REGS)
        self.dma_us = self.dma_at = self.dma_ring = 0
        self.look_us, self.tunes, self.pb1 = look_us, [], 0
        self.mu.mmio_map(0x40020000, 0x2000, self._dma_r, None, self._dma_w, None)
        self.mu.mmio_map(0x40001000, 0x1000, self._tim_r, None, self._tim_w, None)
        self.mu.mmio_map(0x48000000, 0x2000, self._gpio_r, None, self._gpio_w, None)
        self.mu.hook_add(u.UC_HOOK_CODE, self._stub, begin=self.stubs,
                         end=self.stubs + 16 * len(API_NAMES))
        self.mu.hook_add(u.UC_HOOK_CODE, lambda uc, *a: uc.emu_stop(),
                         begin=self.stop, end=self.stop)
        self.mu.reg_write(A.UC_ARM_REG_R0, api)
        self.mu.reg_write(A.UC_ARM_REG_SP, self.sp0)
        self.mu.reg_write(A.UC_ARM_REG_LR, self.stop | 1)
        self.pc = ram + 0x1000 + entry | 1

    def send(self, data):
        for b in data:
            self.wire_free = max(self.wire_free, self.us) + BYTE_US
            self.wire.append((self.wire_free, b))

    def _uart(self):
        while self.wire_at < len(self.wire) and self.wire[self.wire_at][0] <= self.us:
            if len(self.ring) >= RING:
                self.ring.pop(0)
                self.lost += 1
            self.ring.append(self.wire[self.wire_at][1])
            self.wire_at += 1

    def key(self):
        return next((k for a, b, k in self.press if a <= self.us < b), None)

    def _tim_r(self, uc, off, size, _):
        assert off == 0x24
        self.us += 1 if self.ring else 12        # an empty UART: poll less often
        return int(self.us - self.tim0) & 0xFFFF

    def _tim_w(self, uc, off, size, val, _):
        if off == 0x14:
            self.tim0 = self.us
        assert off != 0x28 or val == 95

    def _dma_r(self, uc, off, size, _):
        """CNDTR: puts in the ring what the DMA has read by now"""
        if off == 0x1014:
            return self.ahb
        if off == 0x08:
            return self.dma.get(8, 0)
        assert off == 0x0C and self.dma.get(8, 0) & 1
        self.us += self.look_us
        n, ring = self.dma[0x0C], self.dma[0x14]
        to = int((self.us - self.dma_us) * DMA_HZ / 1e6)
        at = max(self.dma_at, to - n)
        data = np.take(self.air, np.arange(at, to), mode="wrap").tobytes()
        k = min(len(data), n - at % n)
        uc.mem_write(ring + at % n, data[:k])
        uc.mem_write(ring, data[k:])
        self.dma_at = to
        return n - to % n

    def _dma_w(self, uc, off, size, val, _):
        if off == 0x1014:
            self.ahb = val
            return
        assert self.ahb & 1
        self.dma[off] = val
        if off == 8 and val & 1:
            assert val == 0x30A1 and self.dma[0x10] == 0x48000410 and self.regs[0x34] & 15 == 13
            assert self.scratch <= self.dma[0x14] < self.scratch + self.room - self.dma[0x0C]
            self.dma_us, self.dma_at = self.us, 0

    def _gpio_w(self, uc, off, size, val, _):
        if off == 0x418:
            self.row = None
        elif off == 0x428:
            self.row = val

    def _gpio_r(self, uc, off, size, _):
        """columns read high but for the held key's: M and X are on the row of PB11"""
        held = self.key() if self.row == 1 << 11 else None
        return {0x400: self.pb1, 0x810: 0x4000 if held == "M" else 0x6000,
                0x1410: 0 if held == "X" else 1 << 6, 0x410: 1 << 14}.get(off, 0)

    def _stub(self, uc, addr, size, _):
        name, A = API_NAMES[(addr - self.stubs) // 16], self.A
        r0, r1 = uc.reg_read(A.UC_ARM_REG_R0), uc.reg_read(A.UC_ARM_REG_R1)
        self.us += CALL_US.get(name, 2)
        if self.us > 90e6:
            raise AssertionError("still running after 90 s")
        ret = 0
        if self.keyed and self.dead_us and self.us > self.dead_us:
            self.keyed = False
        if name == "fd_write":
            assert r0 not in (0x30, 0x36, 0x37)
            if r0 in self.regs:
                self.regs[r0] = r1
            else:
                self.fd.append((r0, r1, self.us))
        elif name == "fd_read":
            ret = self.rssi if r0 == 0x67 else self.regs[r0]
        elif name == "tune":
            self.us += 30_000
            self.tunes.append((r0, r1))
        elif name == "serial_read":
            self._uart()
            ret = self.ring.pop(0) if self.ring else -1
        elif name == "serial_write":
            out = bytes(uc.mem_read(r0, r1 & 0xFFFF))
            self.us += 3 * len(out)
            if self.host:
                self.send(self.host(out) or b"")
        elif name == "tx_on":
            assert not self.dma.get(8) and self.regs == REGS
            self.keyed = True
            self.log.append(("tx_on", self.us, r0))
        elif name == "tx_off":
            self.keyed = False
            self.log.append(("tx_off", self.us))
        elif name == "tx_pa":
            ret = 0 if self.keyed else -1
        elif name == "delay_us":
            self.us += r0
        elif name == "ms":
            ret = int(self.us / 1000)
        elif name in ("key_poll", "key_down"):
            ret = int(self.key() is not None)
        elif name == "rx_hz":
            ret = self.hz
        elif name == "scratch":
            uc.mem_write(r0, struct.pack("<I", self.room))
            ret = self.scratch
        elif name == "settings_read":
            uc.mem_write(r0, self.settings)
            ret = len(self.settings)
        elif name == "say":
            self.said.append(bytes(uc.mem_read(r0, 60)).split(b"\0")[0].decode())
        elif name == "lcd_text":
            self.lcd[r0] = bytes(uc.mem_read(r1, 40)).split(b"\0")[0].decode()
        else:
            assert name in ("kiss_mode", "lcd_flush"), name
        uc.reg_write(A.UC_ARM_REG_R0, ret & 0xFFFFFFFF)

    def run(self):
        self.mu.emu_start(self.pc, self.stop)
        assert not self.keyed and not self.dma.get(8) and self.ahb == 0x14
        assert self.regs == REGS and (not self.tunes or self.tunes[-1] == (self.hz, 1))
        r = self.mu.reg_read(self.A.UC_ARM_REG_R0)
        return r - (1 << 32) if r >> 31 else r

    def stack_used(self):
        paint = bytes(self.mu.mem_read(self.sp0 - 2048, 2048))
        return 2048 - next(i for i, b in enumerate(paint) if b != 0xA5)

    def tones(self):
        return [(v / WPH, us) for r, v, us in self.fd if r == 0x71 and v]


def decode(radio, lines=240):
    """an ideal Robot 36 receiver: checks the header and every line's framing against one
    clock started at the header (no resync: a slant fails), and returns Y and chroma"""
    hz, at = np.array(radio.tones()).T

    def tone(us):
        return hz[np.searchsorted(at, us, side="right") - 1]
    t0 = at[0] + LEAD_US
    assert abs(tone(t0 + 150_000) - 1900) < 1 and abs(tone(t0 + 305_000) - 1200) < 1
    v = t0 + 610_000
    bits = [tone(v + 15_000 + 30_000 * i) for i in range(10)]
    assert np.allclose(bits, [1200, 1300, 1300, 1300, 1100, 1300, 1300, 1300, 1100, 1200], atol=1)
    y, c = np.zeros((lines, 320)), np.zeros((lines, 160))
    for r in range(lines):
        a = v + 300_000 + 150_000 * r
        assert abs(tone(a + 4_500) - 1200) < 1 and abs(tone(a + 10_500) - 1500) < 1, r
        assert abs(tone(a + 102_250) - (2300 if r & 1 else 1500)) < 1, r
        assert abs(tone(a + 105_250) - 1900) < 1, r
        for out, start, n in ((y, 12_000, 320), (c, 106_000, 160)):
            k = np.searchsorted(at, a + start + 275 * (np.arange(n) + 0.6), side="right") - 1
            out[r] = (hz[k] - 1500) * 255 / 800
    return y, c


@functools.cache
def picture_rows():
    """edges, noise and every level, so the bytes include KISS's own FEND and FESC"""
    from PIL import Image
    a = np.random.default_rng(36).integers(0, 256, (240, 320, 3), dtype=np.uint8)
    a[:80] = np.linspace(0, 255, 320, dtype=np.uint8)[None, :, None]
    a[80:160, :160] = (255, 0, 0)
    return k6_sstv.encode(Image.fromarray(a))


def as_array(rows):
    a = np.frombuffer(b"".join(rows), np.uint8).reshape(240, 480).astype(float)
    return a[:, :320], a[:, 320:]


class Host:
    """lists modes, sets mode 2, sends one picture through k6_sstv.Sender, then STOP"""

    def __init__(self, rows, spoil=None, quit_at=999):
        self.sender, self.spoil, self.quit_at = k6_sstv.Sender(rows), spoil, quit_at
        self.decoder, self.error, self.stopped, self.replies = tnc.KISSDecoder(), None, False, []

    def __call__(self, data):
        new = [f for f in map(tnc.decode_control, self.decoder.feed(data)) if f]
        self.replies += new
        out = b""
        if any(f["op"] == tnc.SET and f["status"] == 0 for f in new):
            out = self.sender.start()
        if self.sender.next >= self.quit_at:
            return b""
        try:
            out += self.sender.feed(data)
        except tnc.ProtocolError as exc:
            self.error = str(exc)
        if (self.sender.done or self.error) and not self.stopped:
            self.stopped = True
            return tnc.control(tnc.STOP)
        return self.spoil(out) if self.spoil and out else out


def send(spoil=None, quit_at=999, **kw):
    host = Host(picture_rows(), spoil, quit_at)
    radio = Radio("fluxtnc", 14, host, **kw)
    radio.send(tnc.control(tnc.LIST) + tnc.control(tnc.SET, b"\x02\x00"))
    return host, radio, radio.run()


@need_clang
def test_sizes():
    for name, level in (("fluxtnc", 14), ("sstvid", 15)):
        src = os.path.join(MOD, name + ".c")
        assert k6mod.source_level(src) == level
        assert len(build(src)[0]) <= 7168            # the most a live install takes


@need_clang
def test_picture_over_kiss_arrives_whole():
    assert any(0xC0 in r and 0xDB in r for r in picture_rows())
    host, radio, ret = send()
    assert host.error is None and host.sender.done and host.sender.missed == 0
    assert radio.lost == 0 and ret == 0
    assert [e[0] for e in radio.log] == ["tx_on", "tx_off"]
    on, off = radio.log
    assert (off[1] - on[1]) / 1000 < on[2] - 1500    # inside the time it asked for
    assert {r for r, *_ in radio.fd} == {0x70, 0x71}
    for got, want in zip(decode(radio), as_array(picture_rows())):
        assert np.abs(got - want).max() < 1
    assert radio.stack_used() < 600
    modes = [tnc.parse_mode_reply(r) for r in host.replies if r["op"] == tnc.LIST]
    assert [m and (m["id"], m["name"], m["max_payload"]) for m in modes] == [
        (1, "APRS-1200", 75), (2, "ROBOT-36", 481), None]
    assert modes[1]["packet_tx"] and modes[1]["packet_rx"] and not modes[0]["packet_rx"]


@need_clang
def test_one_damaged_row_goes_gray_and_the_rest_is_right():
    bad = tnc.kiss_frame(0, bytes([50]) + picture_rows()[50])
    host, radio, _ = send(spoil=lambda out: out.replace(bad, bad[:200] + bad[201:]))
    assert host.sender.done and host.sender.missed == 1
    y, want = decode(radio)[0], as_array(picture_rows())[0]
    assert np.abs(y[50] - 128).max() < 1
    keep = np.arange(240) != 50
    assert np.abs(y[keep] - want[keep]).max() < 1


@need_clang
def test_host_gone_keys_down_soon():
    _, radio, _ = send(quit_at=20, press=[(20e6, 20.2e6, "X")])
    on, off = radio.log
    assert (off[1] - on[1]) / 1e6 < 0.5 + 0.91 + 0.15 * (20 + 6 + 4 + 2)


@need_clang
def test_key_stops_the_picture_and_the_tnc():
    host, radio, ret = send(press=[(5e6, 5.2e6, "X")])
    assert ret == -2 and radio.log[-1][0] == "tx_off"
    assert radio.log[-1][1] < 5.4e6 and "stopped" in host.error


@need_clang
def test_core_time_limit_ends_it():
    host, radio, _ = send(dead_us=6e6)
    assert radio.fd[-2][:2] == (0x70, 0) and "stopped" in host.error


@need_clang
@pytest.mark.parametrize("kw", [{"rssi": RAW_BUSY}, {"hz": 162_550_000}])
def test_never_keys_on_a_busy_channel_or_outside_the_bands(kw):
    host, radio, _ = send(**kw)
    assert radio.log == [] and radio.fd == [] and "not sent" in host.error


@need_clang
def test_not_offered_without_the_memory():
    host, radio, _ = send(room=3500, press=[(3e6, 3.2e6, "X")])
    assert [r["status"] for r in host.replies if r["op"] == tnc.SET] == [2]
    assert radio.log == []


def run_card(call="AG7SU", key="M", **kw):
    settings = bytearray(212)
    settings[163:163 + len(call)] = call.encode()
    radio = Radio("sstvid", 15, settings=bytes(settings), press=[(5e5, 7e5, key)], **kw)
    return radio, radio.run()


@need_clang
@pytest.mark.parametrize("call", ["AG7SU", "KB9ABC", "W1A"])
def test_callsign_card(call):
    radio, ret = run_card(call)
    assert ret == 0 and radio.lcd[2] == call and radio.lcd[1] == "SENT"
    assert [e[0] for e in radio.log] == ["tx_on", "tx_off"]
    y, c = decode(radio)
    bars_y, bars_c = as_array(k6_sstv.encode(k6_sstv.card(call)))
    assert np.abs(y[:80] - bars_y[:80]).max() <= 2   # the bars, as the host draws them
    assert np.abs(c[:80] - bars_c[:80]).max() <= 2
    ink = y[94:164:10] > 200                         # seven dot rows of the callsign
    x = np.flatnonzero(ink.any(0))
    assert ink.any(1).all() and x[0] >= 4 and x[-1] < 316 and abs(x[0] + x[-1] - 319) <= 16
    assert radio.stack_used() < 600


@need_clang
@pytest.mark.parametrize("kw, want", [({"call": ""}, -6), ({"key": "X"}, -4),
                                      ({"hz": 162_550_000}, -2), ({"rssi": RAW_BUSY}, -7)])
def test_card_refuses_without_keying(kw, want):
    radio, ret = run_card(**kw)
    assert ret == want and radio.log == []


def test_host_picture_and_cli(tmp_path):
    from PIL import Image
    src, out = str(tmp_path / "a.png"), str(tmp_path / "p.png")
    Image.new("RGBA", (600, 200), (0, 200, 0, 255)).save(src)
    assert tnc.cli(["sstv", src, "--call", "ag7su", "--preview", out]) == 0
    p = Image.open(out)
    assert p.size == (320, 240) and p.getpixel((160, 120)) == (0, 200, 0)
    assert np.asarray(p)[:20].max() == 255           # the callsign on its bar
    for bad in ([src, "--call", "hello", "--preview", out], ["--call", "AG7SU"],
                [src, "--card", "--call", "AG7SU"]):
        with pytest.raises(SystemExit):
            tnc.cli(["sstv", *bad])
