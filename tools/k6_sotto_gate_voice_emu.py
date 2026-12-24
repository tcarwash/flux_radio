#!/usr/bin/env python3
"""OFFLINE: speech through the hardware-counted mic reader, the linked Cortex-M0 firmware, the Sotto module and virtual RF.

  k6_sotto_gate_voice_emu.py --elf ELF --image BIN --wav SPEECH.wav [--seconds 3] [--level-dbfs -26] [--jitter 0] [--out DIR]

The comparator and TIM3 are not emulated: their counts are computed here from the speech and put in the timer
registers before each linked interrupt runs. The received bits are compared with the native encoder fed the
same PCM the interrupt made. Says nothing about real timing, the mic or RF. SPDX-License-Identifier: MIT
"""
from __future__ import annotations
import argparse, ctypes as C, hashlib, json, subprocess, sys, tempfile, wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from scipy.signal import resample_poly
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP
from modem import k6mod
from sim.k6emu.rf.backend import RFBackend
from sim.k6emu.rf.virtual_link import AirSource, Channel, VirtualAir, VirtualTxBackend
from tools.k6_fsk_emulator_replay import receive
from tools.k6_fsk_virtual_link import HZ
from tools.k6_sotto_module import build
from tools.k6_sotto_opt_bench import mixed_pcm
from tools.k6_sotto_rx4800_dispatch_gate import Dispatcher, ENTRY, STOP
from tools.k6_sotto_virtual_link import prepare, decode_session
from tools.k6_user_store_migrate import BASE, compact

PERIOD = 12000


def speech(path, seconds, dbfs):
    w = wave.open(str(path)); x = np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, w.getnchannels())[:, 0]
    x = resample_poly(x.astype(float), 8000, w.getframerate())[:int(8000 * seconds)]
    return x * (10 ** (dbfs / 20) * 32768 / np.sqrt(np.mean(x ** 2)))


def native(lib, pcm):
    n = C.CDLL(str(lib)); n.slim_enc_bytes.restype = C.c_uint
    for f, a in (('slim_enc_init', 1), ('slim_encode10', 3), ('slim_flush', 2)): getattr(n, f).argtypes = [C.c_void_p] * a
    st = C.create_string_buffer(n.slim_enc_bytes()); n.slim_enc_init(st)
    out, bits = C.create_string_buffer(6), bytearray()
    pcm = np.pad(pcm, (0, -len(pcm) % 80)).astype('<i2')
    for i in range(0, len(pcm), 80):
        if n.slim_encode10(st, C.create_string_buffer(pcm[i:i + 80].tobytes(), 160), out): bits += out.raw
    for _ in range(4):
        if not n.slim_flush(st, out): break
        bits += out.raw
    return bytes(bits)


def run(a):
    want = speech(a.wav, a.seconds, a.level_dbfs)
    with tempfile.TemporaryDirectory(prefix='sotto-gate-') as tmp:
        art = prepare(Path('.'), Path(tmp), pcm=mixed_pcm(), gate=True)
        code, entry = build(True, gp0_irq_tx=True, ram_micro=True, gp0_pga_code=31, gate_gain=a.gain, host_arena_bytes=14976)
        deck = k6mod.image(art['deck'], 0, serial=77, key=None, level=31, lib=14, cards=True)
        packed, _ = compact({14: deck})
        fw = Dispatcher(a.elf, a.image, art['names'], require_rx=False,
                        flash_overrides={} if a.embedded else {0x100000: art['cb'], BASE: packed}, boot_instructions=24_000_000, chip=a.chip)
        b = fw.board; uc = b.uc
        try:
            def mirror(uc, access, addr, size, value, user):
                if (b.regs.get(0x40010000, 2) & 3) == 3 and b.memory_alias_mapped and addr - 0x20000000 + size <= 0x1000:
                    uc.mem_write(addr - 0x20000000, value.to_bytes(size, 'little'))
            uc.hook_add(UC_HOOK_MEM_WRITE, mirror, begin=0x20000000, end=0x20000fff)
            sym = {}
            for l in subprocess.check_output(['llvm-nm', '--demangle', str(a.elf)], text=True).splitlines():
                f = l.split(maxsplit=2)
                if len(f) == 3: sym[f[2]] = int(f[0], 16)
            flush = [v for k, v in sym.items() if k.startswith('aura::ui::mod_flush::')]; assert len(flush) == 1
            uc.hook_add(UC_HOOK_CODE, lambda uc, *_: (uc.reg_write(UC_ARM_REG_R0, 0),
                        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR) | 1)), begin=flush[0], end=flush[0])
            b.fd_regs[0x18] = 0x4525
            fw.verified_cable_stage(code, entry, max_call_quanta=4000)
            b.set_gpio('A', 10, 0)                       # PTT held
            air = VirtualAir(Channel()); b.rf_backend = VirtualTxBackend(air, 240_000, HZ)
            fw.returned = False
            for reg, v in ((UC_ARM_REG_R0, fw.syms['app']), (UC_ARM_REG_R1, 0x20005800), (UC_ARM_REG_SP, 0x20005fe0),
                           (UC_ARM_REG_LR, STOP | 1), (UC_ARM_REG_PC, fw.linked[ENTRY] | 1)): uc.reg_write(reg, v)
            word = lambda at: int.from_bytes(uc.mem_read(at, 4), 'little')
            tramp = 0x20010000; uc.mem_map(tramp, 4096); uc.mem_write(tramp, b'\x70\x47'); back = [False]
            def irq_back(uc, *_): back[0] = True; uc.emu_stop()
            uc.hook_add(UC_HOOK_CODE, irq_back, begin=tramp, end=tramp)
            # the module's first interrupts only settle the reader; the comparator adds a steady offset
            rng = np.random.default_rng(1)
            i = cnt = last_t = 0; due = None; pcm = bytearray(); depth = 0; reg18 = None; frac = 0.; insns = 0; partial = b''
            for _ in range(a.quanta):
                b.run(1024, 256)
                if b.fault or fw.returned: break
                ring = word(sym['SOTTO_GP0_PCM_RING'])
                if not ring: due = None; continue
                if due is None: due = b.cycles + PERIOD; reg18 = b.fd_regs.get(0x18)
                while b.cycles >= due and i < len(want):
                    t = int(rng.integers(20, 20 + a.jitter)) if a.jitter else 20
                    dt = PERIOD + t - last_t
                    f = (dt + (want[i] * 256 / a.gain / 4 + 300) * dt / PERIOD) / 2 + frac
                    cnt = (cnt + int(f)) & 0xffff; frac = f - int(f); last_t = t
                    b.regs[0x40000424] = cnt
                    before = uc.mem_read(ring + 640, 1)[0]
                    # the emulator's TIM17 is its cycle count: set that to the count wanted for the interrupt
                    at = b.cycles; b.cycles = (int(at) & ~0xffff) | t; save = uc.context_save()
                    uc.reg_write(UC_ARM_REG_SP, 0x20005e00); uc.reg_write(UC_ARM_REG_LR, tramp | 1)
                    uc.reg_write(UC_ARM_REG_PC, sym['sotto_gate_irq'] | 1); back[0] = False
                    while not back[0] and not b.fault: b.run(256, 256); insns += 256
                    uc.context_restore(save); b.cycles = at
                    head, tail, off, lost = uc.mem_read(ring + 640, 4)
                    if head != before: pcm += uc.mem_read(ring + (before & 3) * 160, 160)
                    partial = bytes(uc.mem_read(ring + (head & 3) * 160, off * 2))
                    depth = max(depth, (head - tail) & 255)
                    i += 1; due += PERIOD
                    if lost: break
                if i >= len(want): b.set_gpio('A', 10, 1)
            got = np.frombuffer(bytes(pcm) + partial, '<i2')
            r = dict(module_return=fw.module_ret, fault=str(b.fault), interrupts=i, samples=len(got), queue_depth=depth,
                     reg18=[hex(reg18 or 0), hex(b.fd_regs.get(0x18))], module_bytes=len(code),
                     tx_active=b.rf_backend.tx_status()['active'], pcm_ring_cleared=word(sym['SOTTO_GP0_PCM_RING']) == 0,
                     bursts=len(air.bursts), image=hashlib.sha256(a.image.read_bytes()).hexdigest()[:16])
            ref = want[8:8 + len(got)]; e = got - ref; e -= e.mean()
            r['pcm_snr_db'] = round(10 * np.log10(np.mean(ref ** 2) / np.mean(e[800:] ** 2)), 1) if len(got) > 900 else None
            if len(air.bursts) > 2:
                rx = RFBackend(AirSource(air, 240000, air.bursts[0].hz))
                try: frames, _ = receive(rx, tune=air.bursts[0].hz, duration=air.bursts[-1].end + .2, frame_bytes=66,
                                         threshold=4, poll_us=500, scratch_bytes=16384)
                finally: rx.close()
                bits, ses = decode_session(frames); truth = native(Path(tmp) / 'ref.so', got)
                r.update(session=ses, codec_bytes=len(bits), codec_exact=bits == truth)
                if a.out:
                    a.out.mkdir(parents=True, exist_ok=True)
                    (a.out / 'air.bit').write_bytes(bits); got.tofile(a.out / 'mic.raw')
            return r
        finally: fw.close()


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument('--elf', type=Path, required=True); p.add_argument('--image', type=Path, required=True)
p.add_argument('--wav', type=Path, required=True); p.add_argument('--seconds', type=float, default=3)
p.add_argument('--level-dbfs', type=float, default=-26); p.add_argument('--gain', type=int, default=256)
p.add_argument('--jitter', type=int, default=0, help='interrupts late by up to this many clocks')
p.add_argument('--chip', type=lambda v: int(v, 0), default=0x4829, choices=(0x4829, 0x4819), help='0x4819 for the Orange image')
p.add_argument('--embedded', action='store_true', help='K6_SOTTO_EMBED image: leave the codebook and deck out of the SPI flash')
p.add_argument('--quanta', type=int, default=2_000_000); p.add_argument('--out', type=Path)
if __name__ == '__main__': print(json.dumps(run(p.parse_args()), indent=1, default=str))
