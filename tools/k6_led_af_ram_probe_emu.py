#!/usr/bin/env python3
"""Offline-only K6 LED AF RAM probe ownership/cleanup check."""
import contextlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time as real_time
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tools'))

def main():
    from sim.k6emu.__main__ import K6Board
    from tools.k6_shared_api27_cable_scenarios import VirtualPort
    from k6_user_store_migrate import BASE,END,compact
    from k6_install import k6mod
    from k6_live import LiveLink
    import k6_install, k6_live

    image=ROOT/'.local/inbox-tim3-pwm/flux-inbox-tim3-pwm.bin'
    source=ROOT/'c/k6/mod/led_af_ram_probe.c'
    code,entry=k6mod.build(source)
    mod=k6mod.image(code,entry,1795999501,None,level=1)
    with tempfile.TemporaryDirectory() as t:
        spi=bytearray(b'\xff'*(2*1024*1024))
        spi[0xb000:0xb004]=b'AURA'
        spi[BASE:END]=compact({})[0]
        seed=Path(t)/'seed.spi';seed.write_bytes(spi)
        with open(os.devnull,'w') as quiet,contextlib.redirect_stdout(quiet):
            board=K6Board(image,spi_image=seed,adc_inputs={0:0,1:4095},collect_mmio=False)
            port=VirtualPort(board);port.advance(70_000_000)
            vtime=SimpleNamespace(monotonic=port.monotonic,sleep=port.sleep,time=real_time.time)
            old_i=k6_install.time;old_l=k6_live.time
            k6_install.time=vtime;k6_live.time=vtime
            try:
                link=LiveLink(port)
                assert link.status()['standby_idle'] and not link.status()['transmitting']
                gpio_before=board.regs.get(0x48000400,0)
                afr_before=board.regs.get(0x48000420,0)
                clock_before=board.regs.get(0x40021018,0)
                spi_before=bytes(board.flash_data)
                result=link.run_ram(mod,timeout=45.0)
                assert result['returned'] and result['result'] in range(8),result
                assert not link.status()['transmitting']
                assert board.regs.get(0x48000400,0)==gpio_before
                assert board.regs.get(0x48000420,0)==afr_before
                assert board.regs.get(0x40021018,0)==clock_before
                assert board.flash_data==spi_before
                assert not board.fault and not board.powered_off
            finally:
                k6_install.time=old_i;k6_live.time=old_l
    print(json.dumps({'passed':True,'module_bytes':len(code),'module_result':result['result'],
                      'reports':result['reports'],'gpio_restored':True,
                      'tim17_clock_restored':True,'spi_unchanged':True,'no_tx':True,
                      'emulated':True},indent=2))
if __name__=='__main__':main()
